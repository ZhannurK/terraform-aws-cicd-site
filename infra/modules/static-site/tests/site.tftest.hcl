mock_provider "aws" {
  mock_resource "aws_s3_bucket" {
    defaults = {
      id                          = "devops-portfolio-site-test"
      arn                         = "arn:aws:s3:::devops-portfolio-site-test"
      bucket_regional_domain_name = "devops-portfolio-site-test.s3.us-east-1.amazonaws.com"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      id          = "EDFDVBD6EXAMPLE"
      arn         = "arn:aws:cloudfront::000000000000:distribution/EDFDVBD6EXAMPLE"
      domain_name = "d111111abcdef8.cloudfront.net"
    }
  }
}

variables {
  name_prefix = "devops-portfolio"
}

run "bucket_is_private" {
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.site.block_public_acls,
      aws_s3_bucket_public_access_block.site.block_public_policy,
      aws_s3_bucket_public_access_block.site.ignore_public_acls,
      aws_s3_bucket_public_access_block.site.restrict_public_buckets,
    ])
    error_message = "All four public access block settings must be on."
  }

  assert {
    condition     = startswith(aws_s3_bucket.site.bucket_prefix, "devops-portfolio-site-")
    error_message = "The deploy role only has access to buckets with this prefix."
  }
}

run "only_this_distribution_can_read_the_bucket" {
  assert {
    condition = one([
      for s in jsondecode(aws_s3_bucket_policy.site.policy).Statement : s
      if s.Effect == "Allow"
      ]) == {
      Sid       = "AllowCloudFrontRead"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "arn:aws:s3:::devops-portfolio-site-test/*"
      Condition = {
        StringEquals = {
          "AWS:SourceArn" = "arn:aws:cloudfront::000000000000:distribution/EDFDVBD6EXAMPLE"
        }
      }
    }
    error_message = "The only Allow statement must be read access for this distribution."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_s3_bucket_policy.site.policy).Statement :
      s.Effect == "Deny" && try(s.Condition.Bool["aws:SecureTransport"], "") == "false"
    ])
    error_message = "Requests without TLS must be denied."
  }

  assert {
    condition     = aws_cloudfront_origin_access_control.site.signing_behavior == "always"
    error_message = "CloudFront must sign every request to S3."
  }
}

run "site_is_served_over_https" {
  assert {
    condition     = aws_cloudfront_distribution.site.default_cache_behavior[0].viewer_protocol_policy == "redirect-to-https"
    error_message = "HTTP must redirect to HTTPS."
  }

  assert {
    condition     = aws_cloudfront_distribution.site.default_root_object == "index.html"
    error_message = "The root URL must serve index.html."
  }

  assert {
    condition     = output.site_url == "https://d111111abcdef8.cloudfront.net"
    error_message = "site_url must be an https URL without a trailing slash."
  }
}

run "missing_pages_return_404" {
  assert {
    condition = anytrue([
      for r in aws_cloudfront_distribution.site.custom_error_response :
      r.error_code == 403 && r.response_code == 404 && r.response_page_path == "/error.html"
    ])
    error_message = "S3 answers 403 for a missing object; visitors must get error.html with 404."
  }
}

run "security_headers_are_set" {
  assert {
    condition     = aws_cloudfront_response_headers_policy.site.security_headers_config[0].strict_transport_security[0].access_control_max_age_sec == 31536000
    error_message = "HSTS must last one year."
  }

  assert {
    condition     = startswith(aws_cloudfront_response_headers_policy.site.security_headers_config[0].content_security_policy[0].content_security_policy, "default-src 'none';")
    error_message = "The content security policy must deny by default."
  }
}
