terraform {
  required_version = ">= 1.11.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
  backend "s3" {
    # Keep workspace discovery inside the permitted state prefix.
    workspace_key_prefix = "beyond-green/workspaces"
    allowed_account_ids  = ["290592125481"]
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["290592125481"]
  default_tags {
    tags = { Project = "beyond-green", Environment = "demo", ManagedBy = "terraform" }
  }
}

# API Gateway CreateStage currently checks a TagResource action that the IAM
# validator does not recognize. The parent API keeps the project tags; create
# only the stage without default tags instead of granting wildcard permissions.
provider "aws" {
  alias               = "stage"
  region              = "us-east-1"
  allowed_account_ids = ["290592125481"]
}

locals {
  name     = "beyond-green"
  services = toset(["customers", "reports"])
  routes = {
    "GET /customers"       = "customers"
    "GET /customers/{id}"  = "customers"
    "POST /reports/export" = "reports"
  }
  fixtures = merge([
    for tenant in ["tenant-a", "tenant-b"] : {
      for i in range(1, 21) : "${tenant}-${i}" => {
        tenant = { S = tenant }
        id     = { S = format("customer-%03d", i) }
        name   = { S = "Fictitious ${tenant} ${i}" }
      }
    }
  ]...)
}

resource "aws_dynamodb_table" "customers" {
  name         = "${local.name}-customers"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "tenant"
  range_key    = "id"
  attribute {
    name = "tenant"
    type = "S"
  }
  attribute {
    name = "id"
    type = "S"
  }
  on_demand_throughput {
    max_read_request_units  = 10
    max_write_request_units = 5
  }
  server_side_encryption { enabled = true }
}

resource "aws_dynamodb_table_item" "fixture" {
  for_each   = local.fixtures
  table_name = aws_dynamodb_table.customers.name
  hash_key   = aws_dynamodb_table.customers.hash_key
  range_key  = aws_dynamodb_table.customers.range_key
  item       = jsonencode(each.value)
}

resource "aws_cognito_user_pool" "demo" {
  name           = local.name
  user_pool_tier = "LITE"
  admin_create_user_config { allow_admin_create_user_only = true }
  password_policy {
    minimum_length                   = 16
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 1
  }
}

resource "aws_cognito_user_pool_client" "demo" {
  name                          = "${local.name}-cli"
  user_pool_id                  = aws_cognito_user_pool.demo.id
  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true
  access_token_validity         = 15
  id_token_validity             = 15
  refresh_token_validity        = 1
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

resource "aws_cognito_user_group" "membership" {
  for_each     = toset(["tenant-a:reader", "tenant-a:exporter", "tenant-b:reader", "tenant-b:exporter"])
  name         = each.value
  user_pool_id = aws_cognito_user_pool.demo.id
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.services
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = 7
}

resource "aws_iam_role" "lambda" {
  for_each = local.services
  name     = "${local.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "logs" {
  for_each = local.services
  role     = aws_iam_role.lambda[each.key].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.lambda[each.key].arn}:*" }]
  })
}

resource "aws_iam_role_policy" "customers_data" {
  role = aws_iam_role.lambda["customers"].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:Query"], Resource = aws_dynamodb_table.customers.arn }]
  })
}

resource "aws_iam_role_policy" "reports_invoke" {
  role = aws_iam_role.lambda["reports"].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = aws_lambda_function.service["customers"].arn }]
  })
}

data "archive_file" "service" {
  for_each    = local.services
  type        = "zip"
  output_path = "${path.module}/.build/${each.key}.zip"
  source {
    content  = file("${path.module}/../app/common.py")
    filename = "common.py"
  }
  source {
    content  = file("${path.module}/../app/${each.key}.py")
    filename = "${each.key}.py"
  }
}

resource "aws_lambda_function" "service" {
  for_each         = local.services
  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.lambda[each.key].arn
  filename         = data.archive_file.service[each.key].output_path
  source_code_hash = data.archive_file.service[each.key].output_base64sha256
  handler          = "${each.key}.handler"
  runtime          = "python3.12"
  architectures    = ["arm64"]
  layers           = var.datadog_enabled ? [local.datadog_extension_arn] : []
  memory_size      = 128
  timeout          = each.key == "reports" ? 15 : 5
  # This account must keep at least 10 executions unreserved.
  # Use its shared quota; HTTP API and DynamoDB have explicit throughput limits.
  reserved_concurrent_executions = -1
  environment {
    variables = merge(
      each.key == "customers" ? { TABLE_NAME = aws_dynamodb_table.customers.name } : { CUSTOMERS_FUNCTION = "${local.name}-customers" },
      var.datadog_enabled ? merge(local.datadog_environment, { DD_SERVICE = "${local.name}-${each.key}" }) : {}
    )
  }
  depends_on = [aws_iam_role_policy.logs, aws_iam_role_policy.datadog_secret]
}

resource "aws_apigatewayv2_api" "demo" {
  name          = local.name
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.demo.id
  name             = "cognito-jwt"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [aws_cognito_user_pool_client.demo.id]
    issuer   = "https://${aws_cognito_user_pool.demo.endpoint}"
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  for_each               = local.services
  api_id                 = aws_apigatewayv2_api.demo.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.service[each.key].invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 20000
}

resource "aws_apigatewayv2_route" "route" {
  for_each           = local.routes
  api_id             = aws_apigatewayv2_api.demo.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.lambda[each.value].id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
  # Present on Cognito InitiateAuth access tokens, absent from ID tokens.
  # Business permissions are independently checked in each backend.
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}

resource "aws_lambda_permission" "gateway" {
  for_each       = local.routes
  statement_id   = "Gateway${index(sort(keys(local.routes)), each.key)}"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.service[each.value].function_name
  principal      = "apigateway.amazonaws.com"
  source_account = "290592125481"
  source_arn     = "${aws_apigatewayv2_api.demo.execution_arn}/*/${split(" ", each.key)[0]}${replace(split(" ", each.key)[1], "{id}", "*")}"
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = 7
}

resource "aws_apigatewayv2_stage" "demo" {
  provider    = aws.stage
  api_id      = aws_apigatewayv2_api.demo.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit   = 5
    throttling_rate_limit    = 1
    detailed_metrics_enabled = false
  }
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api.arn
    format          = jsonencode({ request_id = "$context.requestId", route = "$context.routeKey", status = "$context.status", latency_ms = "$context.responseLatency", integration_status = "$context.integrationStatus" })
  }
}

output "api_url" { value = aws_apigatewayv2_stage.demo.invoke_url }
output "user_pool_id" { value = aws_cognito_user_pool.demo.id }
output "client_id" { value = aws_cognito_user_pool_client.demo.id }
