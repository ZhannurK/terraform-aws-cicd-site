output "state_bucket" {
  description = "Value for the TF_STATE_BUCKET repository variable."
  value       = aws_s3_bucket.state.id
}

output "plan_role_arn" {
  description = "Value for the AWS_PLAN_ROLE_ARN repository variable."
  value       = aws_iam_role.plan.arn
}

output "dev_deploy_role_arn" {
  description = "Value for the AWS_DEPLOY_ROLE_ARN variable of the dev environment on GitHub."
  value       = aws_iam_role.deploy["dev"].arn
}

output "prod_deploy_role_arn" {
  description = "Value for the AWS_DEPLOY_ROLE_ARN variable of the production environment on GitHub."
  value       = aws_iam_role.deploy["prod"].arn
}
