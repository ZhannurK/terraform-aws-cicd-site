output "bucket_name" {
  description = "Bucket that holds the site files."
  value       = module.site.bucket_name
}

output "distribution_id" {
  description = "CloudFront distribution to invalidate after a deploy."
  value       = module.site.distribution_id
}

output "site_url" {
  description = "Public address of the site."
  value       = module.site.site_url
}
