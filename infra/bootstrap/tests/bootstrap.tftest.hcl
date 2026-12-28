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

run "deploy_role_trusts_only_the_production_environment" {
  assert {
    condition = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = [
          "repo:octo-org@123456/octo-repo@456789:environment:production",
        ]
      }
    }
    error_message = "The deploy role must trust only the production environment."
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

run "deploy_role_has_no_service_wide_wildcards" {
  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.deploy.policy).Statement : [
        for a in s.Action : !contains(["*", "s3:*", "cloudfront:*", "iam:*"], a)
      ]
    ]))
    error_message = "The deploy role must list its actions."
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
    condition     = jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Principal.Federated == "arn:aws:iam::000000000000:oidc-provider/existing"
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
