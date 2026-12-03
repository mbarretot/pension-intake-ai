# Lab version of the Project 1 logical architecture (AWS).
# Edge/network components of the diagram (CloudFront, WAF, VPC, Network Firewall,
# Transit Gateway, Direct Connect, ALB, OpenSearch Serverless) are omitted to keep cost near zero.

data "aws_caller_identity" "current" {}

resource "random_id" "suffix" {
  byte_length = 3
}

locals {
  name = "${var.prefix}-${random_id.suffix.hex}"
  fns = {
    "fn-tramites-api"     = { handler = "handlers.tramites_api", timeout = 15 }
    "fn-procesamiento-ia" = { handler = "handlers.procesamiento_ia", timeout = 120 }
    "fn-revision"         = { handler = "handlers.revision", timeout = 15 }
    "fn-cierre-tramite"   = { handler = "handlers.cierre_tramite", timeout = 30 }
  }
  use_ses = var.ses_sender != ""
}

# ---------------- S3: documents (raw/procesado) ----------------
resource "aws_s3_bucket" "docs" {
  bucket        = "${local.name}-docs"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "docs" {
  bucket                  = aws_s3_bucket.docs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "docs" {
  count  = var.use_floci ? 0 : 1
  bucket = aws_s3_bucket.docs.id
  rule {
    id     = "expire-lab-docs"
    status = "Enabled"
    filter {}
    expiration { days = 30 }
  }
}

# ---------------- DynamoDB (on-demand) ----------------
resource "aws_dynamodb_table" "solicitudes" {
  name         = "${local.name}-solicitudes"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  attribute {
    name = "id"
    type = "S"
  }
  attribute {
    name = "estado"
    type = "S"
  }
  global_secondary_index {
    name            = "estado-index"
    projection_type = "ALL"
    key_schema {
      attribute_name = "estado"
      key_type       = "HASH"
    }
  }
}

resource "aws_dynamodb_table" "indice" {
  count        = var.enable_s3vectors ? 0 : 1
  name         = "${local.name}-indice"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  attribute {
    name = "id"
    type = "S"
  }
}

# ---------------- S3 Vectors (replaces OpenSearch Serverless in the lab) ----------------
resource "aws_s3vectors_vector_bucket" "vectors" {
  count              = var.enable_s3vectors ? 1 : 0
  vector_bucket_name = "${local.name}-vectors"
  force_destroy      = true
}

resource "aws_s3vectors_index" "idx" {
  count              = var.enable_s3vectors ? 1 : 0
  vector_bucket_name = aws_s3vectors_vector_bucket.vectors[0].vector_bucket_name
  index_name         = "idx-tramites"
  data_type          = "float32"
  dimension          = var.enable_ai ? 256 : 64
  distance_metric    = "cosine"
  metadata_configuration {
    non_filterable_metadata_keys = ["resumen"]
  }
}

# ---------------- Messaging ----------------
resource "aws_sqs_queue" "ingesta_dlq" {
  name = "${local.name}-sqs-ingesta-dlq"
}

resource "aws_sqs_queue" "ingesta" {
  name                       = "${local.name}-sqs-ingesta"
  visibility_timeout_seconds = 720 # 6x Lambda timeout
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.ingesta_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_sns_topic" "decision" {
  name = "${local.name}-sns-decision"
}

resource "aws_sqs_queue" "cierre_dlq" {
  name = "${local.name}-sqs-cierre-dlq"
}

resource "aws_sqs_queue" "cierre" {
  name                       = "${local.name}-sqs-cierre"
  visibility_timeout_seconds = 180
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.cierre_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_sns_topic_subscription" "cierre" {
  topic_arn            = aws_sns_topic.decision.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.cierre.arn
  raw_message_delivery = true
}

resource "aws_sqs_queue_policy" "cierre" {
  queue_url = aws_sqs_queue.cierre.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "sns.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.cierre.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_sns_topic.decision.arn } }
    }]
  })
}

# Step 5: S3 Object Created -> EventBridge -> sqs-ingesta (real AWS only; locally the API publishes).
resource "aws_s3_bucket_notification" "eventbridge" {
  count       = var.use_floci ? 0 : 1
  bucket      = aws_s3_bucket.docs.id
  eventbridge = true
}

resource "aws_cloudwatch_event_rule" "object_created" {
  count = var.use_floci ? 0 : 1
  name  = "${local.name}-object-created"
  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["Object Created"]
    detail = {
      bucket = { name = [aws_s3_bucket.docs.id] }
      object = { key = [{ prefix = "raw/" }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "to_sqs" {
  count = var.use_floci ? 0 : 1
  rule  = aws_cloudwatch_event_rule.object_created[0].name
  arn   = aws_sqs_queue.ingesta.arn
}

resource "aws_sqs_queue_policy" "ingesta" {
  count     = var.use_floci ? 0 : 1
  queue_url = aws_sqs_queue.ingesta.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.ingesta.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.object_created[0].arn } }
    }]
  })
}

# ---------------- Bedrock Guardrail (content filter + prompt attacks) ----------------
resource "aws_bedrock_guardrail" "tramites" {
  count                     = var.enable_ai && !var.use_floci ? 1 : 0
  name                      = "${local.name}-guardrail"
  blocked_input_messaging   = "Contenido bloqueado."
  blocked_outputs_messaging = "Contenido bloqueado."
  content_policy_config {
    dynamic "filters_config" {
      for_each = ["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"]
      content {
        type            = filters_config.value
        input_strength  = "MEDIUM"
        output_strength = "MEDIUM"
      }
    }
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }
}

# ---------------- IAM (least privilege, one role for the lab functions) ----------------
resource "aws_iam_role" "lambda" {
  name = "${local.name}-lambda"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "lambda" {
  name = "tramites"
  role = aws_iam_role.lambda.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = ["*"] },
        { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${aws_s3_bucket.docs.arn}/*"] },
        { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query", "dynamodb:Scan"],
        Resource = concat([aws_dynamodb_table.solicitudes.arn, "${aws_dynamodb_table.solicitudes.arn}/index/*"], aws_dynamodb_table.indice[*].arn) },
        { Effect = "Allow", Action = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
        Resource = [aws_sqs_queue.ingesta.arn, aws_sqs_queue.cierre.arn] },
        { Effect = "Allow", Action = ["sns:Publish"], Resource = [aws_sns_topic.decision.arn] },
      ],
      [for st in [
        { Effect = "Allow", Action = ["textract:DetectDocumentText", "bedrock:InvokeModel"], Resource = ["*"] },
      ] : st if var.enable_ai],
      [for arn in aws_bedrock_guardrail.tramites[*].guardrail_arn :
      { Effect = "Allow", Action = ["bedrock:ApplyGuardrail"], Resource = [arn] }],
      [for b in aws_s3vectors_vector_bucket.vectors :
      { Effect = "Allow", Action = ["s3vectors:PutVectors", "s3vectors:QueryVectors", "s3vectors:GetVectors"], Resource = ["${b.vector_bucket_arn}/*"] }],
      [for st in [
        { Effect = "Allow", Action = ["ses:SendEmail"], Resource = ["*"] },
      ] : st if local.use_ses],
    )
  })
}

# ---------------- Lambda functions ----------------
# Built by scripts/build_lambda.py before plan/apply. It lives inside infra/ so a
# remote run in Terrakube (which only receives this directory) still finds it.
locals {
  lambda_zip = "${path.module}/.build/src.zip"
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.fns
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = 7
}

resource "aws_lambda_function" "fn" {
  for_each         = local.fns
  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = each.value.handler
  timeout          = each.value.timeout
  memory_size      = 256
  filename         = local.lambda_zip
  source_code_hash = filebase64sha256(local.lambda_zip)

  environment {
    variables = merge({
      TABLE_NAME          = aws_dynamodb_table.solicitudes.name
      DOCS_BUCKET         = aws_s3_bucket.docs.id
      INGESTA_QUEUE_URL   = aws_sqs_queue.ingesta.url
      DECISION_TOPIC_ARN  = aws_sns_topic.decision.arn
      PUBLISH_INGESTA     = var.use_floci ? "true" : "false"
      AI_MODE             = var.enable_ai ? "aws" : "mock"
      INDEX_BACKEND       = var.enable_s3vectors ? "s3vectors" : "dynamo"
      INDEX_TABLE         = var.enable_s3vectors ? "" : aws_dynamodb_table.indice[0].name
      VECTOR_BUCKET       = var.enable_s3vectors ? aws_s3vectors_vector_bucket.vectors[0].vector_bucket_name : ""
      NOTIFIER            = local.use_ses ? "ses" : "log"
      SES_SENDER          = var.ses_sender
      BEDROCK_CHAT_MODEL  = var.bedrock_chat_model
      BEDROCK_EMBED_MODEL = var.bedrock_embed_model
      GUARDRAIL_ID        = try(aws_bedrock_guardrail.tramites[0].guardrail_id, "")
    }, var.use_floci ? { AWS_ENDPOINT_URL = var.floci_lambda_endpoint } : {})
  }

  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy.lambda]
}

resource "aws_lambda_event_source_mapping" "ingesta" {
  event_source_arn        = aws_sqs_queue.ingesta.arn
  function_name           = aws_lambda_function.fn["fn-procesamiento-ia"].arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  dynamic "scaling_config" {
    for_each = var.use_floci ? [] : [1]
    content { maximum_concurrency = 2 } # caps parallel AI calls (and spend)
  }
}

resource "aws_lambda_event_source_mapping" "cierre" {
  event_source_arn        = aws_sqs_queue.cierre.arn
  function_name           = aws_lambda_function.fn["fn-cierre-tramite"].arn
  batch_size              = 5
  function_response_types = ["ReportBatchItemFailures"]
}

# ---------------- Cognito (JWT for the HTTP API) ----------------
resource "aws_cognito_user_pool" "pool" {
  count                    = var.enable_auth ? 1 : 0
  name                     = "${local.name}-users"
  auto_verified_attributes = ["email"]
  username_attributes      = ["email"]
  admin_create_user_config { allow_admin_create_user_only = true }
}

resource "aws_cognito_user_pool_client" "portal" {
  count               = var.enable_auth ? 1 : 0
  name                = "portal"
  user_pool_id        = aws_cognito_user_pool.pool[0].id
  explicit_auth_flows = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
}

# ---------------- API Gateway (HTTP API) ----------------
resource "aws_apigatewayv2_api" "api" {
  name          = "${local.name}-api"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = ["*"]
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["content-type", "authorization"]
  }
}

resource "aws_apigatewayv2_authorizer" "jwt" {
  count            = var.enable_auth ? 1 : 0
  api_id           = aws_apigatewayv2_api.api.id
  authorizer_type  = "JWT"
  name             = "cognito"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [aws_cognito_user_pool_client.portal[0].id]
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.pool[0].id}"
  }
}

locals {
  routes = {
    "POST /tramites"               = "fn-tramites-api"
    "GET /revision/pendientes"     = "fn-revision"
    "GET /revision/buscar"         = "fn-revision"
    "GET /revision/{id}"           = "fn-revision"
    "POST /revision/{id}/decision" = "fn-revision"
  }
  api_fns = toset(distinct(values(local.routes)))
}

resource "aws_apigatewayv2_integration" "fn" {
  for_each               = local.api_fns
  api_id                 = aws_apigatewayv2_api.api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fn[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "r" {
  for_each           = local.routes
  api_id             = aws_apigatewayv2_api.api.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.fn[each.value].id}"
  authorization_type = var.enable_auth ? "JWT" : "NONE"
  authorizer_id      = var.enable_auth ? aws_apigatewayv2_authorizer.jwt[0].id : null
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.api.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_burst_limit = 10
    throttling_rate_limit  = 5
  }
}

resource "aws_lambda_permission" "api" {
  for_each      = local.api_fns
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.api.execution_arn}/*/*"
}

# ---------------- Cost guardrail ----------------
resource "aws_budgets_budget" "lab" {
  count        = var.alert_email != "" && !var.use_floci ? 1 : 0
  name         = "${local.name}-budget"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_amount)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  # Whole account on purpose: a tag filter needs the cost allocation tag activated
  # in Billing first (up to 24 h), and a lab account should not spend anywhere else.
  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}
