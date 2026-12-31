terraform {
  required_version = "~> 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # The bucket name is passed at init time:
  #   terraform init -backend-config="bucket=<state bucket>"
  # The key must match infra/bootstrap/main.tf.
  backend "s3" {
    key          = "site-dev/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-east-1"

  default_tags {
    tags = {
      Project     = "devops-portfolio"
      Environment = "dev"
      ManagedBy   = "terraform"
      Stack       = "site"
    }
  }
}
