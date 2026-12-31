# ---------- Remote state ----------

resource "aws_s3_bucket" "state" {
  bucket_prefix = "${var.project_name}-tfstate-"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket = aws_s3_bucket.state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# ---------- Environments ----------

locals {
  # Everything that separates one environment from another.
  environments = {
    dev = {
      github_environment = "dev"
      deploy_role        = "${var.project_name}-deploy-dev"
      # The prefix must match name_prefix in infra/envs/dev/main.tf.
      bucket_arn = "arn:aws:s3:::${var.project_name}-dev-site-*"
      # The key must match the backend block in infra/envs/dev/versions.tf.
      state_arn = "${aws_s3_bucket.state.arn}/site-dev/terraform.tfstate"
    }
    prod = {
      github_environment = "production"
      deploy_role        = "${var.project_name}-deploy"
      # The same rules for infra/envs/prod. The names have no "prod" in them
      # because the site is older than the second environment.
      bucket_arn = "arn:aws:s3:::${var.project_name}-site-*"
      state_arn  = "${aws_s3_bucket.state.arn}/site/terraform.tfstate"
    }
  }
}

# ---------- GitHub Actions access without stored keys ----------

locals {
  oidc_host = "token.actions.githubusercontent.com"

  # Repositories created after 2026-07-15 have the numeric IDs in the subject.
  # A deleted and re-registered name therefore does not get access.
  repo_subject = "repo:${var.github_owner}@${var.github_owner_id}/${var.github_repo}@${var.github_repo_id}"

  oidc_provider_arn = (
    var.create_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )

  trusted_subjects = merge(
    { plan = ["${local.repo_subject}:pull_request", "${local.repo_subject}:ref:refs/heads/main"] },
    { for env, e in local.environments : env => ["${local.repo_subject}:environment:${e.github_environment}"] },
  )

  trust_policy = {
    for role, subjects in local.trusted_subjects : role => jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Federated = local.oidc_provider_arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "${local.oidc_host}:aud" = "sts.amazonaws.com"
            "${local.oidc_host}:sub" = subjects
          }
        }
      }]
    })
  }
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 1 : 0

  url            = "https://${local.oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1

  url = "https://${local.oidc_host}"
}

resource "aws_iam_role" "plan" {
  name               = "${var.project_name}-plan"
  description        = "Read-only role for terraform plan in GitHub Actions"
  assume_role_policy = local.trust_policy["plan"]
}

resource "aws_iam_role" "deploy" {
  for_each = local.environments

  name               = each.value.deploy_role
  description        = "Role for releases from the ${each.value.github_environment} environment"
  assume_role_policy = local.trust_policy[each.key]
}

moved {
  from = aws_iam_role.deploy
  to   = aws_iam_role.deploy["prod"]
}

# ---------- Permissions ----------

locals {
  # The plan role reads every environment, a deploy role only its own.
  readable = merge(
    { plan = values(local.environments) },
    { for env, e in local.environments : env => [e] },
  )

  read_statements = { for role, envs in local.readable : role => [
    {
      Sid      = "FindState"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = aws_s3_bucket.state.arn
    },
    {
      Sid      = "ReadState"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = envs[*].state_arn
    },
    {
      Sid    = "ReadSiteBucketSettings"
      Effect = "Allow"
      Action = [
        "s3:GetAccelerateConfiguration",
        "s3:GetBucket*",
        "s3:GetEncryptionConfiguration",
        "s3:GetLifecycleConfiguration",
        "s3:GetReplicationConfiguration",
        "s3:ListBucket",
        "s3:ListTagsForResource",
      ]
      Resource = envs[*].bucket_arn
    },
    {
      Sid    = "ReadCloudFront"
      Effect = "Allow"
      Action = [
        "cloudfront:GetCachePolicy",
        "cloudfront:GetDistribution",
        "cloudfront:GetDistributionConfig",
        "cloudfront:GetOriginAccessControl",
        "cloudfront:GetResponseHeadersPolicy",
        "cloudfront:ListCachePolicies",
        "cloudfront:ListTagsForResource",
      ]
      Resource = "*"
    },
  ] }

  write_statements = { for env, e in local.environments : env => [
    {
      Sid      = "WriteState"
      Effect   = "Allow"
      Action   = ["s3:PutObject"]
      Resource = e.state_arn
    },
    {
      Sid      = "LockState"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      Resource = "${e.state_arn}.tflock"
    },
    {
      Sid    = "ManageSiteBucket"
      Effect = "Allow"
      Action = [
        "s3:CreateBucket",
        "s3:DeleteBucket",
        "s3:DeleteBucketPolicy",
        "s3:ListBucketVersions",
        "s3:PutBucketOwnershipControls",
        "s3:PutBucketPolicy",
        "s3:PutBucketPublicAccessBlock",
        "s3:PutBucketTagging",
        "s3:PutEncryptionConfiguration",
        "s3:TagResource",
        "s3:UntagResource",
      ]
      Resource = e.bucket_arn
    },
    {
      Sid    = "ManageSiteFiles"
      Effect = "Allow"
      Action = [
        "s3:DeleteObject",
        "s3:DeleteObjectVersion",
        "s3:GetObject",
        "s3:PutObject",
      ]
      Resource = "${e.bucket_arn}/*"
    },
    {
      Sid    = "ManageCloudFront"
      Effect = "Allow"
      Action = [
        "cloudfront:CreateDistribution",
        "cloudfront:CreateInvalidation",
        "cloudfront:CreateOriginAccessControl",
        "cloudfront:CreateResponseHeadersPolicy",
        "cloudfront:DeleteDistribution",
        "cloudfront:DeleteOriginAccessControl",
        "cloudfront:DeleteResponseHeadersPolicy",
        "cloudfront:GetInvalidation",
        "cloudfront:TagResource",
        "cloudfront:UntagResource",
        "cloudfront:UpdateDistribution",
        "cloudfront:UpdateOriginAccessControl",
        "cloudfront:UpdateResponseHeadersPolicy",
      ]
      Resource = "*"
    },
  ] }
}

resource "aws_iam_role_policy" "plan" {
  name = "read-site-stack"
  role = aws_iam_role.plan.id

  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = local.read_statements["plan"]
  })
}

resource "aws_iam_role_policy" "deploy" {
  for_each = local.environments

  name = "manage-site-stack"
  role = aws_iam_role.deploy[each.key].id

  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = concat(local.read_statements[each.key], local.write_statements[each.key])
  })
}

moved {
  from = aws_iam_role_policy.deploy
  to   = aws_iam_role_policy.deploy["prod"]
}

# ---------- Budget ----------

# Lives here and not in the site stack, so the email never reaches public CI logs.
resource "aws_budgets_budget" "monthly" {
  name         = "${var.project_name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}
