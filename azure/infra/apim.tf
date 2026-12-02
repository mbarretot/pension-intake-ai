# ---------------- API Management (Consumption: no fixed cost, 1M calls/month free) ----------------
# Clients call APIM with a subscription key; APIM applies rate limiting (and optionally JWT
# validation) and forwards to the Function App using the function key, which never leaves Azure.

resource "azurerm_api_management" "apim" {
  name                = "apim-${local.name}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  publisher_name      = "architecture-projects lab"
  publisher_email     = var.alert_email
  sku_name            = "Consumption_0"
  tags                = local.tags
}

# The function key is filled in by scripts/deploy.sh after the code is deployed
# (keys only exist once the Functions host has started).
resource "azurerm_api_management_named_value" "func_key" {
  name                = "func-key"
  resource_group_name = azurerm_resource_group.rg.name
  api_management_name = azurerm_api_management.apim.name
  display_name        = "func-key"
  secret              = true
  value               = "set-by-deploy-script"
  lifecycle { ignore_changes = [value] }
}

resource "azurerm_api_management_backend" "func" {
  name                = "fn-tramites"
  resource_group_name = azurerm_resource_group.rg.name
  api_management_name = azurerm_api_management.apim.name
  protocol            = "http"
  url                 = "https://${azurerm_function_app_flex_consumption.fn.default_hostname}/api"
  credentials {
    header = { "x-functions-key" = "{{func-key}}" }
  }
  depends_on = [azurerm_api_management_named_value.func_key]
}

resource "azurerm_api_management_api" "tramites" {
  name                  = "tramites-api"
  resource_group_name   = azurerm_resource_group.rg.name
  api_management_name   = azurerm_api_management.apim.name
  revision              = "1"
  display_name          = "Tramites API"
  path                  = "tramites-api"
  protocols             = ["https"]
  subscription_required = true
}

locals {
  apim_operations = {
    registrar  = { method = "POST", url = "/tramites", name = "Registrar tramite" }
    pendientes = { method = "GET", url = "/revision/pendientes", name = "Listar pendientes" }
    buscar     = { method = "GET", url = "/revision/buscar", name = "Busqueda semantica" }
    detalle    = { method = "GET", url = "/revision/{id}", name = "Detalle" }
    decision   = { method = "POST", url = "/revision/{id}/decision", name = "Registrar decision" }
  }
}

resource "azurerm_api_management_api_operation" "op" {
  for_each            = local.apim_operations
  operation_id        = each.key
  api_name            = azurerm_api_management_api.tramites.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = azurerm_resource_group.rg.name
  display_name        = each.value.name
  method              = each.value.method
  url_template        = each.value.url

  dynamic "template_parameter" {
    for_each = strcontains(each.value.url, "{id}") ? [1] : []
    content {
      name     = "id"
      type     = "string"
      required = true
    }
  }
}

resource "azurerm_api_management_api_policy" "tramites" {
  api_name            = azurerm_api_management_api.tramites.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = azurerm_resource_group.rg.name

  xml_content = <<-XML
    <policies>
      <inbound>
        <base />
        <cors allow-credentials="false">
          <allowed-origins>
            <origin>https://${azurerm_static_web_app.portal.default_host_name}</origin>
            <origin>http://localhost:7071</origin>
          </allowed-origins>
          <allowed-methods><method>GET</method><method>POST</method></allowed-methods>
          <allowed-headers><header>*</header></allowed-headers>
        </cors>
        <rate-limit calls="20" renewal-period="60" />
        %{~if var.apim_jwt_audience != ""~}
        <validate-jwt header-name="Authorization" failed-validation-httpcode="401">
          <openid-config url="https://login.microsoftonline.com/${data.azurerm_client_config.current.tenant_id}/v2.0/.well-known/openid-configuration" />
          <audiences><audience>${var.apim_jwt_audience}</audience></audiences>
        </validate-jwt>
        %{~endif~}
        <set-query-parameter name="code" exists-action="delete" />
        <set-backend-service backend-id="${azurerm_api_management_backend.func.name}" />
      </inbound>
      <backend><base /></backend>
      <outbound><base /></outbound>
      <on-error><base /></on-error>
    </policies>
  XML
}

resource "azurerm_api_management_subscription" "lab" {
  resource_group_name = azurerm_resource_group.rg.name
  api_management_name = azurerm_api_management.apim.name
  api_id              = replace(azurerm_api_management_api.tramites.id, "/;rev=.*/", "")
  display_name        = "lab"
  state               = "active"
}
