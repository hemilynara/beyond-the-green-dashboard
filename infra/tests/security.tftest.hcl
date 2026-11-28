mock_provider "aws" {
  alias           = "stage"
  override_during = plan
}

mock_provider "aws" {
  override_during = plan
  mock_resource "aws_apigatewayv2_api" {
    defaults = { execution_arn = "arn:aws:execute-api:us-east-1:290592125481:demo123" }
  }
  mock_resource "aws_dynamodb_table" {
    defaults = { arn = "arn:aws:dynamodb:us-east-1:290592125481:table/beyond-green-customers" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:us-east-1:290592125481:function:beyond-green-customers" }
  }
}

run "security_contract" {
  command = plan

  assert {
    condition     = length(aws_dynamodb_table_item.fixture) == 40
    error_message = "Demo must contain exactly 40 fictional records."
  }
  assert {
    condition     = alltrue([for r in aws_apigatewayv2_route.route : r.authorization_type == "JWT" && contains(r.authorization_scopes, "aws.cognito.signin.user.admin")])
    error_message = "Every route must require a Cognito access token."
  }
  assert {
    condition     = alltrue([for p in aws_lambda_permission.gateway : can(regex("/\\*/(GET|POST)/[^/]", p.source_arn)) && p.source_account == "290592125481"])
    error_message = "API invocation ARN must have a valid method/path and account restriction."
  }
  assert {
    condition     = jsondecode(aws_iam_role_policy.customers_data.policy).Statement[0].Action == ["dynamodb:GetItem", "dynamodb:Query"]
    error_message = "Customers role must not scan or write."
  }
  assert {
    condition     = jsondecode(aws_iam_role_policy.reports_invoke.policy).Statement[0].Action == ["lambda:InvokeFunction"]
    error_message = "Reports role must only invoke customers."
  }
  assert {
    condition     = alltrue([for l in aws_cloudwatch_log_group.lambda : l.retention_in_days == 7]) && aws_cloudwatch_log_group.api.retention_in_days == 7
    error_message = "Bound log retention for demo."
  }
  assert {
    condition     = aws_cognito_user_pool.demo.admin_create_user_config[0].allow_admin_create_user_only && !aws_cognito_user_pool_client.demo.generate_secret
    error_message = "No self-registration or client secret."
  }
  assert {
    condition     = aws_apigatewayv2_stage.demo.default_route_settings[0].throttling_rate_limit == 1 && aws_dynamodb_table.customers.on_demand_throughput[0].max_read_request_units == 10 && aws_dynamodb_table.customers.on_demand_throughput[0].max_write_request_units == 5
    error_message = "Keep explicit throughput limits for the low-cost demo."
  }
}

run "datadog_secret_and_scope" {
  command = plan
  assert {
    condition     = alltrue([for p in aws_iam_role_policy.datadog_secret : jsondecode(p.policy).Statement[0].Action == ["secretsmanager:GetSecretValue"] && jsondecode(p.policy).Statement[0].Resource == local.datadog_api_key_secret_arn]) && length(aws_iam_role_policy.datadog_secret) == 2
    error_message = "Only the two runtime roles may read the one Datadog secret."
  }
  assert {
    condition     = alltrue([for f in aws_lambda_function.service : !contains(keys(f.environment[0].variables), "DD_API_KEY") && f.environment[0].variables.DD_SITE == "datadoghq.com" && f.environment[0].variables.DD_TRACE_ENABLED == "false" && f.environment[0].variables.DD_CAPTURE_LAMBDA_PAYLOAD == "false" && length(f.layers) == 1])
    error_message = "Never store the API key in Terraform; restrict collection to US1 metrics/logs."
  }
}

run "datadog_disabled" {
  command = plan
  variables { datadog_enabled = false }
  assert {
    condition     = length(aws_iam_role_policy.datadog_secret) == 0 && alltrue([for f in aws_lambda_function.service : length(f.layers) == 0 && !contains(keys(f.environment[0].variables), "DD_API_KEY_SECRET_ARN")])
    error_message = "Disabling Datadog must remove its layer, environment and secret permissions."
  }
}
