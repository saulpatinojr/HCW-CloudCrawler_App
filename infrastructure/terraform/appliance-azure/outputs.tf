# Identifiers and addresses only. No output is marked sensitive because none holds a secret.

output "resource_group_name" {
  description = "The resource group that holds everything this folder creates."
  value       = azurerm_resource_group.app.name
}
output "appliance_app_name" {
  value = azurerm_container_app.appliance.name
}
output "azure_mcp_app_name" {
  value = azurerm_container_app.azure_mcp.name
}
output "appliance_fqdn" {
  description = "The appliance's address. Reachable from appliance_allowed_ip_ranges only; with none listed, from inside the environment only."
  value       = local.appliance_fqdn # not the app's own attribute: that lags one apply behind when the app is opened or closed
}
output "web_page" {
  description = "Open this in a browser to use the appliance; null while it is closed."
  value       = local.appliance_external && local.create_sign_in ? "https://${local.appliance_fqdn}/" : null
}
output "azure_mcp_fqdn" {
  description = "The Azure MCP app's address. Internal: only the appliance can reach it."
  value       = azurerm_container_app.azure_mcp.ingress[0].fqdn
}
output "appliance_image" {
  description = "The appliance image the plan deploys, by digest."
  value       = var.image_ref
}
output "azure_mcp_image" {
  description = "The Azure MCP Server image the plan deploys, by digest."
  value       = var.azure_mcp_image_ref
}
output "azure_mcp_args" {
  description = "The arguments the Azure MCP container is started with, in order."
  value       = local.azure_mcp_args
}
output "appliance_settings" {
  description = "The settings the appliance container receives. Identifiers and addresses only; there is no secret here."
  value       = local.appliance_env
}
output "azure_mcp_settings" {
  description = "The settings the Azure MCP container receives. Identifiers and switches only; there is no secret here."
  value       = local.azure_mcp_env
}
output "appliance_identity_client_id" {
  description = "Client id of the appliance's identity (CC_AZMCP_IDENTITY_CLIENT_ID). It cannot read Azure; its one Azure role, with keep_records, is on the container its records are in."
  value       = azurerm_user_assigned_identity.appliance.client_id
}
output "azure_mcp_identity_principal_id" {
  description = "Object id of the identity that reads Azure. Reader on reader_scopes is its only role."
  value       = azurerm_user_assigned_identity.azure_mcp.principal_id
}
output "azure_mcp_application_client_id" {
  description = "Client id of the Azure MCP server's app registration. It has no password and no certificate."
  value       = azuread_application.azure_mcp.client_id
}
output "azure_mcp_audience" {
  description = "The audience of the token the appliance sends to the Azure MCP app (CC_AZMCP_AUDIENCE)."
  value       = local.azure_mcp_audience
}
output "azure_mcp_telemetry" {
  description = "Plain words: whether the Azure MCP container sends usage telemetry to Microsoft."
  value       = var.azure_mcp_telemetry_enabled ? "on: the server's default (usage telemetry goes to Microsoft)" : "off: AZURE_MCP_COLLECT_TELEMETRY=false"
}
output "appliance_auth_audience" {
  description = "What a caller's token must be for (CC_ENTRA_AUDIENCE)."
  value       = local.appliance_auth_audience
}
output "sign_in_application_client_id" {
  description = "Client id of the sign-in registration this folder created; null when the owner supplied one."
  value       = one(azuread_application.sign_in[*].client_id)
}
output "client_application_client_id" {
  description = "Client id scripts/cloud_crawler.py signs people in with; null while the appliance is internal."
  value       = one(azuread_application.client[*].client_id)
}
output "records_kept_in" {
  description = "The storage account that keeps the appliance's records across a restart; null when they are kept in memory only."
  value       = one(azurerm_storage_account.records[*].name)
}
output "reader_scopes" {
  description = "What the Azure MCP identity may read."
  value       = var.reader_scopes
}
