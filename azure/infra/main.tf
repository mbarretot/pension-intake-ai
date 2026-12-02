# Lab version of the Project 1 logical architecture (Azure).
# Networking/edge components of the diagram (Front Door, App Gateway, APIM, Firewall,
# ExpressRoute, Private Endpoints) are intentionally omitted to keep the cost near zero.

data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

locals {
  name         = "${var.prefix}-${random_string.suffix.result}"
  flat         = replace("${var.prefix}${random_string.suffix.result}", "-", "")
  tags         = { project = "01-tramites-ia", env = "lab", owner = "architecture-projects" }
  fn_principal = azurerm_function_app_flex_consumption.fn.identity[0].principal_id
}

resource "azurerm_resource_group" "rg" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

# ---------------- Observability ----------------
resource "azurerm_log_analytics_workspace" "law" {
  name                = "law-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1 # hard cap for the lab
  tags                = local.tags
}

resource "azurerm_application_insights" "appi" {
  name                = "appi-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  workspace_id        = azurerm_log_analytics_workspace.law.id
  application_type    = "web"
  tags                = local.tags
}

# ---------------- Storage: documents (raw/procesado) + queues ----------------
resource "azurerm_storage_account" "sa" {
  name                            = "st${substr(local.flat, 0, 22)}"
  location                        = azurerm_resource_group.rg.location
  resource_group_name             = azurerm_resource_group.rg.name
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

resource "azurerm_storage_container" "docs" {
  name                  = "documentos"
  storage_account_id    = azurerm_storage_account.sa.id
  container_access_type = "private"
}

resource "azurerm_storage_container" "deploy" {
  name                  = "deploy"
  storage_account_id    = azurerm_storage_account.sa.id
  container_access_type = "private"
}

# Storage Queues replace Service Bus in the lab (no fixed cost, same async pattern).
resource "azurerm_storage_queue" "ingesta" {
  name               = "ingesta"
  storage_account_id = azurerm_storage_account.sa.id
}

resource "azurerm_storage_queue" "decisiones" {
  name               = "decisiones"
  storage_account_id = azurerm_storage_account.sa.id
}

# Step 5: BlobCreated -> Event Grid -> queue "ingesta".
resource "azurerm_eventgrid_system_topic" "blob" {
  name                = "evgt-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  source_resource_id  = azurerm_storage_account.sa.id
  topic_type          = "Microsoft.Storage.StorageAccounts"
  tags                = local.tags
}

resource "azurerm_eventgrid_system_topic_event_subscription" "blob_to_queue" {
  name                = "blobcreated-to-ingesta"
  system_topic        = azurerm_eventgrid_system_topic.blob.name
  resource_group_name = azurerm_resource_group.rg.name

  included_event_types = ["Microsoft.Storage.BlobCreated"]
  subject_filter {
    subject_begins_with = "/blobServices/default/containers/documentos/blobs/raw/"
  }
  storage_queue_endpoint {
    storage_account_id = azurerm_storage_account.sa.id
    queue_name         = azurerm_storage_queue.ingesta.name
  }
}

# ---------------- Cosmos DB (serverless: pay per request, no idle cost) ----------------
resource "azurerm_cosmosdb_account" "cosmos" {
  name                = "cosmos-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  offer_type          = "Standard"
  kind                = "GlobalDocumentDB"
  capabilities { name = "EnableServerless" }
  consistency_policy { consistency_level = "Session" }
  geo_location {
    location          = azurerm_resource_group.rg.location
    failover_priority = 0
  }
  local_authentication_enabled = false # Managed Identity only
  tags                         = local.tags
}

resource "azurerm_cosmosdb_sql_database" "db" {
  name                = "tramites"
  resource_group_name = azurerm_resource_group.rg.name
  account_name        = azurerm_cosmosdb_account.cosmos.name
}

resource "azurerm_cosmosdb_sql_container" "solicitudes" {
  name                = "solicitudes"
  resource_group_name = azurerm_resource_group.rg.name
  account_name        = azurerm_cosmosdb_account.cosmos.name
  database_name       = azurerm_cosmosdb_sql_database.db.name
  partition_key_paths = ["/id"]
}

resource "azurerm_cosmosdb_sql_container" "indice" {
  name                = "indice"
  resource_group_name = azurerm_resource_group.rg.name
  account_name        = azurerm_cosmosdb_account.cosmos.name
  database_name       = azurerm_cosmosdb_sql_database.db.name
  partition_key_paths = ["/id"]
}

# ---------------- AI Search (Free tier: 50 MB, vector + hybrid) ----------------
resource "azurerm_search_service" "search" {
  name                         = "srch-${local.name}"
  location                     = var.search_location
  resource_group_name          = azurerm_resource_group.rg.name
  sku                          = "free"
  local_authentication_enabled = true
  authentication_failure_mode  = "http403"
  tags                         = local.tags
}

# ---------------- Azure AI services ----------------
resource "azurerm_cognitive_account" "docintel" {
  count                 = var.enable_openai ? 1 : 0
  name                  = "di-${local.name}"
  location              = azurerm_resource_group.rg.location
  resource_group_name   = azurerm_resource_group.rg.name
  kind                  = "FormRecognizer"
  sku_name              = "F0" # free: 500 pages/month
  custom_subdomain_name = "di-${local.name}"
  local_auth_enabled    = false
  tags                  = local.tags
}

resource "azurerm_cognitive_account" "safety" {
  count                 = var.enable_openai ? 1 : 0
  name                  = "cs-${local.name}"
  location              = azurerm_resource_group.rg.location
  resource_group_name   = azurerm_resource_group.rg.name
  kind                  = "ContentSafety"
  sku_name              = "F0" # free: 5k text records/month
  custom_subdomain_name = "cs-${local.name}"
  local_auth_enabled    = false
  tags                  = local.tags
}

resource "azurerm_cognitive_account" "openai" {
  count                 = var.enable_openai ? 1 : 0
  name                  = "aoai-${local.name}"
  location              = azurerm_resource_group.rg.location
  resource_group_name   = azurerm_resource_group.rg.name
  kind                  = "OpenAI"
  sku_name              = "S0" # pay per token only
  custom_subdomain_name = "aoai-${local.name}"
  local_auth_enabled    = false
  tags                  = local.tags
}

resource "azurerm_cognitive_deployment" "chat" {
  count                = var.enable_openai ? 1 : 0
  name                 = var.openai_chat_model.name
  cognitive_account_id = azurerm_cognitive_account.openai[0].id
  model {
    format  = "OpenAI"
    name    = var.openai_chat_model.name
    version = var.openai_chat_model.version
  }
  sku {
    name     = "GlobalStandard"
    capacity = 10 # 10K TPM cap also limits spend
  }
}

resource "azurerm_cognitive_deployment" "embed" {
  count                = var.enable_openai ? 1 : 0
  name                 = var.openai_embedding_model.name
  cognitive_account_id = azurerm_cognitive_account.openai[0].id
  model {
    format  = "OpenAI"
    name    = var.openai_embedding_model.name
    version = var.openai_embedding_model.version
  }
  sku {
    name     = "Standard"
    capacity = 10
  }
}

# ---------------- Communication Services (Email) ----------------
resource "azurerm_email_communication_service" "email" {
  count               = var.enable_email ? 1 : 0
  name                = "ecs-${local.name}"
  resource_group_name = azurerm_resource_group.rg.name
  data_location       = "United States"
  tags                = local.tags
}

resource "azurerm_email_communication_service_domain" "managed" {
  count             = var.enable_email ? 1 : 0
  name              = "AzureManagedDomain"
  email_service_id  = azurerm_email_communication_service.email[0].id
  domain_management = "AzureManaged"
}

resource "azurerm_communication_service" "acs" {
  count               = var.enable_email ? 1 : 0
  name                = "acs-${local.name}"
  resource_group_name = azurerm_resource_group.rg.name
  data_location       = "United States"
  tags                = local.tags
}

resource "azurerm_communication_service_email_domain_association" "assoc" {
  count                    = var.enable_email ? 1 : 0
  communication_service_id = azurerm_communication_service.acs[0].id
  email_service_domain_id  = azurerm_email_communication_service_domain.managed[0].id
}

# ---------------- Key Vault (secrets that do not support Managed Identity) ----------------
resource "azurerm_key_vault" "kv" {
  name                       = "kv-${substr(local.flat, 0, 21)}"
  location                   = azurerm_resource_group.rg.location
  resource_group_name        = azurerm_resource_group.rg.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = false
  soft_delete_retention_days = 7
  tags                       = local.tags
}

resource "azurerm_role_assignment" "kv_deployer" {
  scope                = azurerm_key_vault.kv.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "time_sleep" "kv_rbac" {
  depends_on      = [azurerm_role_assignment.kv_deployer]
  create_duration = "60s"
}

resource "azurerm_key_vault_secret" "search_key" {
  name         = "search-admin-key"
  value        = azurerm_search_service.search.primary_key
  key_vault_id = azurerm_key_vault.kv.id
  depends_on   = [time_sleep.kv_rbac]
}

resource "azurerm_key_vault_secret" "acs" {
  count        = var.enable_email ? 1 : 0
  name         = "acs-connection-string"
  value        = azurerm_communication_service.acs[0].primary_connection_string
  key_vault_id = azurerm_key_vault.kv.id
  depends_on   = [time_sleep.kv_rbac]
}

# ---------------- Static Web App (analyst portal, Free tier + Entra ID built-in auth) ----------------
resource "azurerm_static_web_app" "portal" {
  name                = "swa-portal-revision-${random_string.suffix.result}"
  location            = "eastus2"
  resource_group_name = azurerm_resource_group.rg.name
  sku_tier            = "Free"
  sku_size            = "Free"
  tags                = local.tags
}

# ---------------- Function App (Flex Consumption) ----------------
resource "azurerm_service_plan" "plan" {
  name                = "asp-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = local.tags
}

resource "azurerm_function_app_flex_consumption" "fn" {
  name                = "func-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  service_plan_id     = azurerm_service_plan.plan.id

  storage_container_type      = "blobContainer"
  storage_container_endpoint  = "${azurerm_storage_account.sa.primary_blob_endpoint}${azurerm_storage_container.deploy.name}"
  storage_authentication_type = "StorageAccountConnectionString"
  storage_access_key          = azurerm_storage_account.sa.primary_access_key

  runtime_name           = "python"
  runtime_version        = "3.12"
  maximum_instance_count = 40
  instance_memory_in_mb  = 2048

  identity { type = "SystemAssigned" }

  site_config {
    application_insights_connection_string = azurerm_application_insights.appi.connection_string
    cors {
      allowed_origins = ["https://${azurerm_static_web_app.portal.default_host_name}", "http://localhost:7071"]
    }
  }

  app_settings = merge({
    # Identity-based connection used by queue triggers and by the adapters.
    TRAMITES_STORAGE__blobServiceUri  = azurerm_storage_account.sa.primary_blob_endpoint
    TRAMITES_STORAGE__queueServiceUri = azurerm_storage_account.sa.primary_queue_endpoint
    COSMOS_ENDPOINT                   = azurerm_cosmosdb_account.cosmos.endpoint
    COSMOS_DATABASE                   = azurerm_cosmosdb_sql_database.db.name
    INDEX_BACKEND                     = "aisearch"
    SEARCH_ENDPOINT                   = "https://${azurerm_search_service.search.name}.search.windows.net"
    SEARCH_KEY                        = "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.search_key.versionless_id})"
    PUBLISH_INGESTA                   = "false" # Event Grid feeds the queue
    AI_MODE                           = var.enable_openai ? "azure" : "mock"
    EMBED_DIMS                        = var.enable_openai ? "1536" : "64"
    }, var.enable_openai ? {
    DOCINTEL_ENDPOINT       = azurerm_cognitive_account.docintel[0].endpoint
    CONTENT_SAFETY_ENDPOINT = azurerm_cognitive_account.safety[0].endpoint
    AOAI_ENDPOINT           = azurerm_cognitive_account.openai[0].endpoint
    AOAI_CHAT_DEPLOYMENT    = azurerm_cognitive_deployment.chat[0].name
    AOAI_EMBED_DEPLOYMENT   = azurerm_cognitive_deployment.embed[0].name
    } : {}, var.enable_email ? {
    NOTIFIER              = "acs"
    ACS_CONNECTION_STRING = "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.acs[0].versionless_id})"
    ACS_SENDER            = "DoNotReply@${azurerm_email_communication_service_domain.managed[0].from_sender_domain}"
  } : { NOTIFIER = "log" })

  tags = local.tags
}

# ---------------- RBAC for the Function's Managed Identity ----------------
locals {
  fn_roles = merge({
    blob  = { scope = azurerm_storage_account.sa.id, role = "Storage Blob Data Contributor" }
    queue = { scope = azurerm_storage_account.sa.id, role = "Storage Queue Data Contributor" }
    kv    = { scope = azurerm_key_vault.kv.id, role = "Key Vault Secrets User" }
    }, var.enable_openai ? {
    di     = { scope = azurerm_cognitive_account.docintel[0].id, role = "Cognitive Services User" }
    safety = { scope = azurerm_cognitive_account.safety[0].id, role = "Cognitive Services User" }
    openai = { scope = azurerm_cognitive_account.openai[0].id, role = "Cognitive Services OpenAI User" }
  } : {})
}

resource "azurerm_role_assignment" "fn" {
  for_each             = local.fn_roles
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = local.fn_principal
}

# Cosmos DB data-plane role: Built-in Data Contributor.
resource "azurerm_cosmosdb_sql_role_assignment" "fn" {
  resource_group_name = azurerm_resource_group.rg.name
  account_name        = azurerm_cosmosdb_account.cosmos.name
  role_definition_id  = "${azurerm_cosmosdb_account.cosmos.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002"
  principal_id        = local.fn_principal
  scope               = azurerm_cosmosdb_account.cosmos.id
}

# ---------------- Cost guardrail ----------------
resource "azurerm_consumption_budget_resource_group" "budget" {
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.rg.id
  amount            = var.budget_amount
  time_grain        = "Monthly"
  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }
  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      enabled        = true
      threshold      = notification.value
      operator       = "GreaterThanOrEqualTo"
      threshold_type = "Actual"
      contact_emails = [var.alert_email]
    }
  }
  lifecycle { ignore_changes = [time_period] }
}

# Read-only data-plane access for humans (Azure portal Data Explorer). Key auth is
# disabled, so Owner/Contributor alone cannot read items.
resource "azurerm_cosmosdb_sql_role_assignment" "readers" {
  for_each            = toset(var.cosmos_reader_principal_ids)
  resource_group_name = azurerm_resource_group.rg.name
  account_name        = azurerm_cosmosdb_account.cosmos.name
  role_definition_id  = "${azurerm_cosmosdb_account.cosmos.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000001"
  principal_id        = each.value
  scope               = azurerm_cosmosdb_account.cosmos.id
}
