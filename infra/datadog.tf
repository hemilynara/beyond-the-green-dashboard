variable "datadog_enabled" {
  description = "Send Lambda metrics and allowlisted application logs to Datadog US1."
  type        = bool
  default     = true
}

locals {
  # An ARN is a reference, never the API key. Secret value is not read by Terraform.
  datadog_api_key_secret_arn = "arn:aws:secretsmanager:us-east-1:290592125481:secret:beyond-green/datadog/api-key-UQuyPO"
  datadog_extension_arn      = "arn:aws:lambda:us-east-1:464622532012:layer:Datadog-Extension-ARM:104"
  datadog_environment = {
    DD_SITE                           = "datadoghq.com"
    DD_API_KEY_SECRET_ARN             = local.datadog_api_key_secret_arn
    DD_ENV                            = "demo"
    DD_TAGS                           = "project:beyond-green"
    DD_VERSION                        = "mvp-datadog-1"
    DD_TRACE_ENABLED                  = "false"
    DD_PROFILING_ENABLED              = "false"
    DD_SERVERLESS_APPSEC_ENABLED      = "false"
    DD_CAPTURE_LAMBDA_PAYLOAD         = "false"
    DD_LOGS_ENABLED                   = "true"
    DD_SERVERLESS_LOGS_ENABLED        = "true"
    DD_LOGS_CONFIG_FORCE_USE_HTTP     = "true"
    DD_SERVERLESS_FLUSH_STRATEGY      = "end"
    DD_API_KEY_SECRET_RELOAD_INTERVAL = "3600"
    DD_LOG_LEVEL                      = "warn"
    # Preserve business decisions; avoid shipping platform chatter or arbitrary output.
    DD_LOGS_CONFIG_PROCESSING_RULES = jsonencode([{
      type    = "include_at_match"
      name    = "demo_application_events_only"
      pattern = "\"event\"\\s*:\\s*\"(authorization|count_completed|export_completed|request_failed)\""
    }])
  }
}

resource "aws_iam_role_policy" "datadog_secret" {
  for_each = var.datadog_enabled ? local.services : toset([])
  name     = "datadog-api-key-read"
  role     = aws_iam_role.lambda[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = local.datadog_api_key_secret_arn
    }]
  })
}
