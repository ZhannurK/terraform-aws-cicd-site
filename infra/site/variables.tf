variable "aws_region" {
  description = "AWS region for the site bucket."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Prefix for resource names and value of the Project tag."
  type        = string
  default     = "devops-portfolio"
}
