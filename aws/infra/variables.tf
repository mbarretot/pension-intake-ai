variable "region" {
  type    = string
  default = "us-east-1"
}

variable "prefix" {
  type    = string
  default = "tramites"
}

variable "use_floci" {
  description = "Deploy against the local Floci emulator instead of AWS."
  type        = bool
  default     = false
}

variable "floci_endpoint" {
  type    = string
  default = "http://localhost:4566"
}

variable "floci_lambda_endpoint" {
  description = "Endpoint the Lambda containers use to reach Floci (docker network name)."
  type        = string
  default     = "http://floci-aws:4566"
}

variable "enable_ai" {
  description = "Use Textract + Bedrock + Guardrails. false = AI mocks (zero AI cost)."
  type        = bool
  default     = true
}

variable "bedrock_chat_model" {
  type    = string
  default = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "bedrock_embed_model" {
  type    = string
  default = "amazon.titan-embed-text-v2:0"
}

variable "enable_s3vectors" {
  description = "Use S3 Vectors as the vector index (cheap). false = DynamoDB brute-force index."
  type        = bool
  default     = true
}

variable "enable_auth" {
  description = "Protect the HTTP API with a Cognito JWT authorizer."
  type        = bool
  default     = true
}

variable "ses_sender" {
  description = "Verified SES identity used as sender. Empty = log notifier."
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Email for the monthly budget alerts. Empty = no budget."
  type        = string
  default     = ""
}

variable "budget_amount" {
  type    = number
  default = 10
}
