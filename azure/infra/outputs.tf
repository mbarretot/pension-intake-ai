output "resource_group" { value = azurerm_resource_group.rg.name }
output "function_app_name" { value = azurerm_function_app_flex_consumption.fn.name }
output "api_base" { value = "https://${azurerm_function_app_flex_consumption.fn.default_hostname}/api" }
output "portal_url" { value = "https://${azurerm_static_web_app.portal.default_host_name}" }

output "swa_deployment_token" {
  value     = azurerm_static_web_app.portal.api_key
  sensitive = true
}
