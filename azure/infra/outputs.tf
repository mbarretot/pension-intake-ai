output "resource_group" { value = azurerm_resource_group.rg.name }
output "function_app_name" { value = azurerm_function_app_flex_consumption.fn.name }
output "api_base" { value = "https://${azurerm_function_app_flex_consumption.fn.default_hostname}/api" }
output "portal_url" { value = "https://${azurerm_static_web_app.portal.default_host_name}" }

output "swa_deployment_token" {
  value     = azurerm_static_web_app.portal.api_key
  sensitive = true
}

output "apim_name" { value = azurerm_api_management.apim.name }
output "apim_api_base" { value = "${azurerm_api_management.apim.gateway_url}/${azurerm_api_management_api.tramites.path}" }

output "apim_subscription_key" {
  value     = azurerm_api_management_subscription.lab.primary_key
  sensitive = true
}
