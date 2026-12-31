module "site" {
  source = "../../modules/static-site"

  # The deploy role has access only to buckets with this prefix:
  # see infra/bootstrap/main.tf.
  name_prefix = "devops-portfolio-dev"
}
