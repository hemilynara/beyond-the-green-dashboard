mock_provider "aws" {
  override_during = plan
  mock_resource "aws_s3_bucket" {
    defaults = {
      id  = "beyond-green-tfstate-290592125481-us-east-1"
      arn = "arn:aws:s3:::beyond-green-tfstate-290592125481-us-east-1"
    }
  }
}

run "bootstrap_contract" {
  command = plan
  assert {
    condition     = !aws_s3_bucket.state.force_destroy && aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "State must be versioned and force_destroy must be disabled."
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets
    ])
    error_message = "All public access protections must be enabled."
  }
  assert {
    condition     = aws_s3_bucket_ownership_controls.state.rule[0].object_ownership == "BucketOwnerEnforced"
    error_message = "ACLs must be disabled."
  }
  assert {
    condition     = one(aws_s3_bucket_server_side_encryption_configuration.state.rule).apply_server_side_encryption_by_default[0].sse_algorithm == "AES256"
    error_message = "State encryption must be enabled."
  }
  assert {
    condition     = jsondecode(aws_s3_bucket_policy.https_only.policy).Statement[0].Effect == "Deny" && jsondecode(aws_s3_bucket_policy.https_only.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false"
    error_message = "HTTP access must be denied."
  }
  assert {
    condition     = aws_iam_role_policy.terraform_plan.role == "beyond-green-github-deploy"
    error_message = "Attach only the reviewed plan policy to the existing GitHub role."
  }
}
