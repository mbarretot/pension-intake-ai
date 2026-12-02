# One-time bootstrap (run locally with `az login` + `terraform login`):
#   * Entra ID app + service principal trusted by HCP Terraform via OIDC (no secrets)
#   * RBAC on the subscription for that identity
#   * HCP Terraform project + workspace + variables for ../infra
terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.20" }
    azuread = { source = "hashicorp/azuread", version = "~> 3.0" }
    tfe     = { source = "hashicorp/tfe", version = "~> 0.60" }
  }
}

variable "subscription_id" { type = string }
variable "alert_email" { type = string }
variable "hcp_organization" {
  type    = string
  default = "my-hcp-org"
}
variable "workspace_name" {
  type    = string
  default = "tramites-ia-azure"
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}
provider "azuread" {}
provider "tfe" {
  organization = var.hcp_organization
}

data "azurerm_subscription" "current" {}
data "azuread_client_config" "current" {}

# ---------------- HCP Terraform ----------------
resource "tfe_project" "labs" {
  name = "architecture-projects"
}

resource "tfe_workspace" "ws" {
  name              = var.workspace_name
  project_id        = tfe_project.labs.id
  description       = "Project 01 - AI request processing (Azure lab)"
  terraform_version = "~> 1.10"
  working_directory = "" # CLI-driven: the infra/ folder is uploaded on each run
  tag_names         = ["lab", "azure", "proyecto-01"]
}

resource "tfe_workspace_settings" "ws" {
  workspace_id   = tfe_workspace.ws.id
  execution_mode = "remote" # plan/apply run in HCP and are visible step by step in the UI
}

# ---------------- Entra ID identity for HCP runs (OIDC, no client secret) ----------------
resource "azuread_application" "hcp" {
  display_name = "hcp-terraform-${var.workspace_name}"
  owners       = [data.azuread_client_config.current.object_id]
}

resource "azuread_service_principal" "hcp" {
  client_id = azuread_application.hcp.client_id
  owners    = [data.azuread_client_config.current.object_id]
}

resource "azuread_application_federated_identity_credential" "phase" {
  for_each       = toset(["plan", "apply"])
  application_id = azuread_application.hcp.id
  display_name   = "hcp-${var.workspace_name}-${each.key}"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = "https://app.terraform.io"
  subject        = "organization:${var.hcp_organization}:project:${tfe_project.labs.name}:workspace:${var.workspace_name}:run_phase:${each.key}"
}

# Contributor creates resources; RBAC Administrator lets the lab create its own role assignments.
resource "azurerm_role_assignment" "hcp" {
  for_each             = toset(["Contributor", "Role Based Access Control Administrator"])
  scope                = data.azurerm_subscription.current.id
  role_definition_name = each.key
  principal_id         = azuread_service_principal.hcp.object_id
}

# ---------------- Workspace variables ----------------
locals {
  env_vars = {
    TFC_AZURE_PROVIDER_AUTH = "true"
    TFC_AZURE_RUN_CLIENT_ID = azuread_application.hcp.client_id
    ARM_SUBSCRIPTION_ID     = var.subscription_id
    ARM_TENANT_ID           = data.azurerm_subscription.current.tenant_id
  }
  tf_vars = {
    subscription_id = var.subscription_id
    alert_email     = var.alert_email
  }
}

resource "tfe_variable" "env" {
  for_each     = local.env_vars
  workspace_id = tfe_workspace.ws.id
  category     = "env"
  key          = each.key
  value        = each.value
}

resource "tfe_variable" "tf" {
  for_each     = local.tf_vars
  workspace_id = tfe_workspace.ws.id
  category     = "terraform"
  key          = each.key
  value        = each.value
}

output "workspace_url" {
  value = "https://app.terraform.io/app/${var.hcp_organization}/workspaces/${var.workspace_name}"
}
