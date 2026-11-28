# Separate root: run with an existing temporary administrative session only after
# explicit approval. Do not run this root using the GitHub application role.
terraform {
  required_version = ">= 1.11.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  # Bootstrap state stays local; never mix it with the application backend.
  backend "local" {}
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["290592125481"]
  default_tags {
    tags = { Project = "beyond-green", Environment = "demo", ManagedBy = "terraform" }
  }
}

resource "aws_s3_bucket" "state" {
  bucket        = "beyond-green-tfstate-290592125481-us-east-1"
  force_destroy = false
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "https_only" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.state]
}

resource "aws_iam_role_policy" "terraform_plan" {
  name   = "beyond-green-terraform-plan"
  role   = "beyond-green-github-deploy"
  policy = file("${path.module}/plan-policy.json")
}

output "state_bucket" {
  value = aws_s3_bucket.state.id
}

output "github_variable_to_set" {
  value = "TF_STATE_BUCKET=${aws_s3_bucket.state.bucket}"
}
