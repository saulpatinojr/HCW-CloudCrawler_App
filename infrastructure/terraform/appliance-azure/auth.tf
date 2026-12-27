# How the appliance signs in to the Azure MCP app (ADR 0008, decision 2.4).
#
# The owner's directory gets ONE app registration, for the Azure MCP server. It defines one application role,
# Mcp.Tools.ReadWrite.All (the name the server checks; the server runs with --read-only, so no writing tool exists to
# call). The role is assigned to the appliance's managed identity, and to nothing else. The appliance asks its own
# identity endpoint for a token whose audience is this registration and sends it with each call; the Azure MCP server
# checks it with the directory's PUBLIC signing keys.
#
# So this file creates no password, no certificate and no federated credential: a token for this registration is only
# ever checked, and the registration itself never signs in anywhere.
#
# The appliance's OWN callers are a separate registration (ADR 0004): sign_in.tf creates it, unless the owner made one
# as the README describes and passes it in as appliance_auth_audience. A token for one is not accepted by the other.

locals {
  # Deterministic, so a re-created registration keeps the same role id and a plan never shows it as new (the same
  # trick the Cloud Assessor App's root uses).
  azure_mcp_role_id = uuidv5("url", "https://github.com/saulpatinojr/HCW-CloudCrawler_App/app-role/${local.azure_mcp_role_value}")
  # The role name Azure MCP Server 3.0.0 accepts from an application (ADR 0008, fact 9). Not a variable: the server
  # decides it.
  azure_mcp_role_value = "Mcp.Tools.ReadWrite.All"
  # The audience the appliance asks its token for: the registration's Application ID URI.
  azure_mcp_audience = "api://${azuread_application.azure_mcp.client_id}"
}

resource "azuread_application" "azure_mcp" {
  display_name            = "Cloud Crawler Azure MCP server (${var.environment})"
  description             = "Sign-in for the Azure MCP Server container of the Cloud Crawler appliance. Holds no password and no certificate. Managed by Terraform."
  sign_in_audience        = "AzureADMyOrg"
  prevent_duplicate_names = true

  api {
    # Version 2 tokens, as Microsoft's sample registration for Azure MCP Server asks for.
    requested_access_token_version = 2
  }

  app_role {
    id                   = local.azure_mcp_role_id
    value                = local.azure_mcp_role_value
    display_name         = "Azure MCP Tools ReadWrite All"
    description          = "Application permission for Azure MCP tool calls. The server runs read-only."
    allowed_member_types = ["Application"]
    enabled              = true
  }

  lifecycle {
    # azuread_application_identifier_uri owns the URI: it can only be set after the client id exists.
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "azure_mcp" {
  application_id = azuread_application.azure_mcp.id
  identifier_uri = "api://${azuread_application.azure_mcp.client_id}"
}

# app_role_assignment_required = true: the directory refuses to issue a token for this registration to anything that
# has not been given the role, so nothing else in the directory can even obtain a token the server would have to turn
# away. A second lock in front of the server's own check, not a replacement for it.
resource "azuread_service_principal" "azure_mcp" {
  client_id                    = azuread_application.azure_mcp.client_id
  app_role_assignment_required = true

  # Made after the URI, so removed before it: Entra refuses to delete this while the URI of its registration changes.
  depends_on = [azuread_application_identifier_uri.azure_mcp]
}

# The one assignment: the appliance's managed identity may call the Azure MCP app.
resource "azuread_app_role_assignment" "appliance" {
  app_role_id         = local.azure_mcp_role_id
  principal_object_id = azurerm_user_assigned_identity.appliance.principal_id
  resource_object_id  = azuread_service_principal.azure_mcp.object_id
}
