output "bucket_name" {
  description = "Bucket that holds the site files."
  value       = aws_s3_bucket.site.id
}

output "distribution_id" {
  description = "CloudFront distribution to invalidate after a deploy."
  value       = aws_cloudfront_distribution.site.id
}

output "site_url" {
  description = "Public address of the site."
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}
