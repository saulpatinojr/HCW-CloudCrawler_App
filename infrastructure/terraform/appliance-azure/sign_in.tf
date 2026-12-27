# The appliance's own sign-in (ADR 0004): the registration its callers get a token for. The README describes making it by
# hand; made here, it is in the same state as everything else, so removing the deployment removes it as well. Skipped
# when appliance_auth_audience names a registration the owner made.
#
# Like the one in auth.tf it holds no password, certificate or federated credential: it only names an audience.

locals {
  sign_in_scope_id        = uuidv5("url", "https://github.com/saulpatinojr/HCW-CloudCrawler_App/scope/access_as_user")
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
      id                         = local.sign_in_scope_id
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

  # Made after the URI, so removed before it: Entra refuses to delete this while the URI of its registration changes.
  depends_on = [azuread_application_identifier_uri.sign_in]
}

# The all-zero role id is Entra's "default access": the registration defines no application role of its own.
resource "azuread_app_role_assignment" "sign_in_user" {
  for_each            = local.create_sign_in ? toset(var.sign_in_user_object_ids) : toset([])
  app_role_id         = "00000000-0000-0000-0000-000000000000"
  principal_object_id = each.value
  resource_object_id  = azuread_service_principal.sign_in[0].object_id
}

# What people sign in WITH once the appliance is open (ADR 0009, 0010): the web page and the program
# scripts/cloud_crawler.py. A public client: both run on a person's own computer, so it has no password or certificate.
# The answer goes back to the page's own address, or to that computer (http://localhost), and nowhere else.
# It is an application of its own so that no other program, the Azure CLI
# included, has to be allowed to ask without a consent screen.
resource "azuread_application" "client" {
  count                   = local.create_sign_in && local.appliance_external ? 1 : 0
  display_name            = "HCW Cloud Crawler client (${var.environment})"
  description             = "The web page and the command people use to sign in to the Cloud Crawler appliance. Holds no password and no certificate. Managed by Terraform."
  sign_in_audience        = "AzureADMyOrg"
  prevent_duplicate_names = true

  public_client {
    redirect_uris = ["http://localhost"]
  }

  single_page_application {
    redirect_uris = ["https://${local.appliance_fqdn}/"]
  }

  required_resource_access {
    resource_app_id = azuread_application.sign_in[0].client_id
    resource_access {
      id   = local.sign_in_scope_id
      type = "Scope"
    }
  }
}

resource "azuread_service_principal" "client" {
  count     = length(azuread_application.client)
  client_id = azuread_application.client[0].client_id
}

# Only this client may ask for the scope without a consent screen. Another one could still ask a listed person for consent,
# where the directory allows that, so this does not prove which program is calling. Who may sign in is still sign_in_user above.
resource "azuread_application_pre_authorized" "client" {
  count                = length(azuread_application.client)
  application_id       = azuread_application.sign_in[0].id
  authorized_client_id = azuread_application.client[0].client_id
  permission_ids       = [local.sign_in_scope_id]
}
