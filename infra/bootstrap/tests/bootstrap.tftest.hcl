mock_provider "aws" {
  mock_resource "aws_s3_bucket" {
    defaults = {
      id  = "devops-portfolio-tfstate-test"
      arn = "arn:aws:s3:::devops-portfolio-tfstate-test"
    }
  }

  mock_resource "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::000000000000:oidc-provider/created"
    }
  }

  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::000000000000:oidc-provider/existing"
    }
  }
}

variables {
  github_owner    = "octo-org"
  github_owner_id = "123456"
  github_repo     = "octo-repo"
  github_repo_id  = "456789"
  budget_email    = "owner@example.com"
}

run "plan_role_trusts_only_pull_requests_and_main" {
  assert {
    condition = jsondecode(aws_iam_role.plan.assume_role_policy).Statement[0].Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = [
          "repo:octo-org@123456/octo-repo@456789:pull_request",
          "repo:octo-org@123456/octo-repo@456789:ref:refs/heads/main",
        ]
      }
    }
    error_message = "The plan role must trust exactly pull requests and main."
  }
}

run "each_deploy_role_trusts_only_its_own_environment" {
  assert {
    condition = {
      for env, role in aws_iam_role.deploy :
      env => jsondecode(role.assume_role_policy).Statement[0].Condition
      } == {
      dev = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = [
            "repo:octo-org@123456/octo-repo@456789:environment:dev",
          ]
        }
      }
      prod = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = [
            "repo:octo-org@123456/octo-repo@456789:environment:production",
          ]
        }
      }
    }
    error_message = "A deploy role must trust exactly one GitHub environment."
  }

  assert {
    condition     = aws_iam_role.deploy["prod"].name == "devops-portfolio-deploy"
    error_message = "Renaming the production role would break the ARN saved on GitHub."
  }
}

run "deploy_roles_reach_only_their_own_buckets_and_state" {
  assert {
    condition = {
      for env, policy in aws_iam_role_policy.deploy : env => toset([
        for arn in flatten([for s in jsondecode(policy.policy).Statement : s.Resource]) : arn
        if arn != "*"
      ])
      } == {
      dev = toset([
        "arn:aws:s3:::devops-portfolio-tfstate-test",
        "arn:aws:s3:::devops-portfolio-tfstate-test/site-dev/terraform.tfstate",
        "arn:aws:s3:::devops-portfolio-tfstate-test/site-dev/terraform.tfstate.tflock",
        "arn:aws:s3:::devops-portfolio-dev-site-*",
        "arn:aws:s3:::devops-portfolio-dev-site-*/*",
      ])
      prod = toset([
        "arn:aws:s3:::devops-portfolio-tfstate-test",
        "arn:aws:s3:::devops-portfolio-tfstate-test/site/terraform.tfstate",
        "arn:aws:s3:::devops-portfolio-tfstate-test/site/terraform.tfstate.tflock",
        "arn:aws:s3:::devops-portfolio-site-*",
        "arn:aws:s3:::devops-portfolio-site-*/*",
      ])
    }
    error_message = "A deploy role must not reach the files or the state of the other environment."
  }
}

run "plan_role_cannot_write" {
  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.plan.policy).Statement : [
        for a in s.Action : can(regex("^(s3|cloudfront):(Get|List)", a))
      ]
    ]))
    error_message = "The plan role may only use Get and List actions."
  }
}

run "deploy_roles_have_no_service_wide_wildcards" {
  assert {
    condition = alltrue(flatten([
      for policy in aws_iam_role_policy.deploy : [
        for s in jsondecode(policy.policy).Statement : [
          for a in s.Action : !contains(["*", "s3:*", "cloudfront:*", "iam:*"], a)
        ]
      ]
    ]))
    error_message = "The deploy roles must list their actions."
  }
}

run "creates_the_oidc_provider_by_default" {
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 1
    error_message = "The provider must be created."
  }

  assert {
    condition     = jsondecode(aws_iam_role.plan.assume_role_policy).Statement[0].Principal.Federated == "arn:aws:iam::000000000000:oidc-provider/created"
    error_message = "Roles must trust the created provider."
  }
}

run "reuses_an_existing_oidc_provider" {
  # A separate state, so nothing from the previous run is destroyed first.
  state_key = "existing_provider"

  variables {
    create_oidc_provider = false
  }

  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "AWS allows one provider per URL, so a second one must not be created."
  }

  assert {
    condition     = jsondecode(aws_iam_role.deploy["prod"].assume_role_policy).Statement[0].Principal.Federated == "arn:aws:iam::000000000000:oidc-provider/existing"
    error_message = "Roles must trust the existing provider."
  }
}

run "state_bucket_is_private_and_versioned" {
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets,
    ])
    error_message = "State can contain secrets, so the bucket must be private."
  }

  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "Versioning is the way back from a broken state file."
  }
}

run "rejects_a_missing_budget_email" {
  command = plan

  variables {
    budget_email = ""
  }

  expect_failures = [var.budget_email]
}
