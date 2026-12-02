variable "subscription_id" {
  description = "Azure subscription used for the lab."
  type        = string
}

variable "location" {
  description = "Region. East US 2 matches the diagram and has every service used here."
  type        = string
  default     = "eastus2"
}

variable "prefix" {
  description = "Short prefix for resource names."
  type        = string
  default     = "tramites"
}

variable "enable_openai" {
  description = "Deploy Azure OpenAI + Document Intelligence + Content Safety. false = functions run with AI mocks (zero AI cost)."
  type        = bool
  default     = true
}

variable "openai_chat_model" {
  type    = object({ name = string, version = string })
  default = { name = "gpt-4.1-mini", version = "2025-04-14" }
}

variable "openai_embedding_model" {
  type    = object({ name = string, version = string })
  default = { name = "text-embedding-3-small", version = "1" }
}

variable "enable_email" {
  description = "Deploy Communication Services Email with an Azure-managed domain."
  type        = bool
  default     = true
}

variable "budget_amount" {
  description = "Monthly budget (USD) for the resource group. Alerts at 50%, 80% and 100%."
  type        = number
  default     = 10
}

variable "alert_email" {
  description = "Email that receives budget alerts."
  type        = string
}

variable "apim_jwt_audience" {
  description = "Optional. Entra ID app (client) ID whose tokens APIM must validate (validate-jwt). Empty = subscription key only."
  type        = string
  default     = ""
}

variable "search_location" {
  description = "Region for AI Search (Free tier capacity varies by region; override when the main region is full)"
  type        = string
  default     = "eastus"
}

variable "cosmos_reader_principal_ids" {
  description = "Entra object IDs (e.g. your user) granted Cosmos DB Built-in Data Reader, needed for Data Explorer because key auth is disabled"
  type        = list(string)
  default     = []
}
