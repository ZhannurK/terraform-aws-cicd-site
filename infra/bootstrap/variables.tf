variable "aws_region" {
  description = "AWS region for the state bucket."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Prefix for resource names. Must match the stacks in infra/envs."
  type        = string
  default     = "devops-portfolio"
}

variable "github_owner" {
  description = "GitHub user or organization that owns the repository."
  type        = string
}

variable "github_owner_id" {
  description = "Numeric ID of the owner. GitHub puts it into the OIDC subject."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "github_owner_id must be a number."
  }
}

variable "github_repo" {
  description = "Repository name without the owner."
  type        = string
}

variable "github_repo_id" {
  description = "Numeric ID of the repository. GitHub puts it into the OIDC subject."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repo_id))
    error_message = "github_repo_id must be a number."
  }
}

variable "create_oidc_provider" {
  description = "Set to false if the account already has the GitHub OIDC provider. AWS allows one per URL."
  type        = bool
  default     = true
}

variable "budget_email" {
  description = "Address for budget alerts."
  type        = string
  sensitive   = true

  # Caught here, because AWS would reject it only after half of the stack exists.
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+[.][^@ ]+$", var.budget_email))
    error_message = "budget_email must be an email address."
  }
}

variable "budget_limit_usd" {
  description = "Monthly budget in US dollars."
  type        = number
  default     = 5
}
