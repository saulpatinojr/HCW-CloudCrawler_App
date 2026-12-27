# The appliance's own sign-in (ADR 0004): the registration its callers get a token for. The README describes making it by
# hand; made here, it is in the same state as everything else, so removing the deployment removes it as well. Skipped
# when appliance_auth_audience names a registration the owner made.
#
# Like the one in auth.tf it holds no password, certificate or federated credential: it only names an audience.

locals {
  create_sign_in          = var.appliance_auth_audience == null
  appliance_auth_audience = local.create_sign_in ? "api://${azuread_application.sign_in[0].client_id} ${azuread_application.sign_in[0].client_id}" : var.appliance_auth_audience
}

resource "azuread_application" "sign_in" {
  count                   = local.create_sign_in ? 1 : 0
  display_name            = "HCW Cloud Crawler API (${var.environment})"
  description             = "Sign-in for the people who use the Cloud Crawler appliance. Holds no password and no certificate. Managed by Terraform."
  sign_in_audience        = "AzureADMyOrg"
  prevent_duplicate_names = true

  api {
    requested_access_token_version = 2

    # The delegated scope a person's token must carry for the human-only tools (CC_ENTRA_HUMAN_SCOPE's default).
    oauth2_permission_scope {
      id                         = uuidv5("url", "https://github.com/saulpatinojr/HCW-CloudCrawler_App/scope/access_as_user")
      value                      = "access_as_user"
      type                       = "User"
      enabled                    = true
      admin_consent_display_name = "Act as the signed-in user"
      admin_consent_description  = "Lets a client call Cloud Crawler as the signed-in user."
      user_consent_display_name  = "Use Cloud Crawler as you"
      user_consent_description   = "Lets this client call Cloud Crawler as you."
    }
  }

  lifecycle {
    # azuread_application_identifier_uri owns the URI: it can only be set after the client id exists.
    ignore_changes = [identifier_uris]
  }
}

resource "azuread_application_identifier_uri" "sign_in" {
  count          = local.create_sign_in ? 1 : 0
  application_id = azuread_application.sign_in[0].id
  identifier_uri = "api://${azuread_application.sign_in[0].client_id}"
}

# Only the assigned people can get a token.
resource "azuread_service_principal" "sign_in" {
  count                        = local.create_sign_in ? 1 : 0
  client_id                    = azuread_application.sign_in[0].client_id
  app_role_assignment_required = true
}

# The all-zero role id is Entra's "default access": the registration defines no application role of its own.
resource "azuread_app_role_assignment" "sign_in_user" {
  for_each            = local.create_sign_in ? toset(var.sign_in_user_object_ids) : toset([])
  app_role_id         = "00000000-0000-0000-0000-000000000000"
  principal_object_id = each.value
  resource_object_id  = azuread_service_principal.sign_in[0].object_id
}
