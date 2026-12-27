# The hosted run's guards and plumbing (ADR 0008, decisions 1, 2 and 6). Plan-only, with mock providers: no
# credential, no network, no directory and no subscription is touched, so `terraform test` is safe to run anywhere
# (CI runs it without any sign-in). `override_during = plan` gives the mocked resources their placeholder ids while
# planning, so the settings built from them can be compared (it needs Terraform 1.11 or later). What these runs prove is what the configuration says at plan time. They do not
# prove how Azure, Entra or either container behaves; the owner's first deployment does
# (https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/).

mock_provider "azurerm" {
  mock_resource "azurerm_user_assigned_identity" {
    override_during = plan
    # Both identities get these same placeholders; the tests below only need them to be known and well formed.
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/hcw-sample-rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/hcw-sample-id"
      client_id    = "00000000-0000-0000-0000-000000000011"
      principal_id = "00000000-0000-0000-0000-000000000012"
    }
  }
  mock_resource "azurerm_storage_account" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/hcw-sample-rg/providers/Microsoft.Storage/storageAccounts/hcwsamplestrecords"
    }
  }
  mock_resource "azurerm_storage_container" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/hcw-sample-rg/providers/Microsoft.Storage/storageAccounts/hcwsamplestrecords/blobServices/default/containers/records"
    }
  }
  mock_resource "azurerm_container_app_environment" {
    override_during = plan
    defaults = {
      id             = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/hcw-sample-rg/providers/Microsoft.App/managedEnvironments/hcw-sample-env"
      default_domain = "hcw-sample-env.example.test"
    }
  }
}

mock_provider "azuread" {
  mock_resource "azuread_application" {
    override_during = plan
    defaults = {
      id        = "/applications/00000000-0000-0000-0000-000000000014"
      client_id = "00000000-0000-0000-0000-000000000004"
    }
  }
}

variables {
  image_ref               = "docker.io/hybridcloudworks/img-cc-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  tenant_id               = "00000000-0000-0000-0000-000000000002"
  reader_scopes           = ["/subscriptions/00000000-0000-0000-0000-000000000001"]
  appliance_auth_audience = "api://00000000-0000-0000-0000-000000000003"
  location                = "samplecentral"
  location_short          = "smp"
  # The defaults, written out: terraform test also reads a terraform.tfvars in this folder.
  environment                 = "prod"
  sign_in_user_object_ids     = []
  appliance_allowed_ip_ranges = []
  keep_records                = false
  read_every_hours            = 0
}

# The shape of the deployment: two apps, both internal, one copy each, by digest.
run "two_internal_apps_one_replica_each" {
  command = plan
  assert {
    condition     = azurerm_container_app.appliance.ingress[0].external_enabled == false
    error_message = "the appliance must have internal ingress"
  }
  assert {
    condition     = azurerm_container_app.azure_mcp.ingress[0].external_enabled == false
    error_message = "the Azure MCP app must have internal ingress"
  }
  assert {
    condition     = azurerm_container_app.appliance.ingress[0].allow_insecure_connections == false && azurerm_container_app.azure_mcp.ingress[0].allow_insecure_connections == false
    error_message = "plain HTTP from callers must not be accepted"
  }
  assert {
    condition     = azurerm_container_app.appliance.ingress[0].target_port == 8080 && azurerm_container_app.azure_mcp.ingress[0].target_port == 8080
    error_message = "both containers listen on 8080"
  }
  assert {
    condition     = azurerm_container_app.appliance.template[0].min_replicas == 1 && azurerm_container_app.appliance.template[0].max_replicas == 1
    error_message = "the appliance runs exactly one copy (each works on its own ledger)"
  }
  assert {
    condition     = azurerm_container_app.azure_mcp.template[0].min_replicas == 1 && azurerm_container_app.azure_mcp.template[0].max_replicas == 1
    error_message = "the Azure MCP app runs exactly one copy, always on"
  }
  assert {
    condition     = azurerm_container_app.appliance.template[0].container[0].image == var.image_ref
    error_message = "the appliance runs image_ref"
  }
  assert {
    condition     = azurerm_container_app.azure_mcp.template[0].container[0].image == "mcr.microsoft.com/azure-sdk/azure-mcp@sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa"
    error_message = "the Azure MCP app runs the pinned 3.0.0 digest by default"
  }
}

# Health probes: Container Apps ignores the Dockerfile's HEALTHCHECK.
run "health_probes" {
  command = plan
  assert {
    condition = alltrue([
      azurerm_container_app.appliance.template[0].container[0].startup_probe[0].path == "/api/health",
      azurerm_container_app.appliance.template[0].container[0].liveness_probe[0].path == "/api/health",
      azurerm_container_app.appliance.template[0].container[0].readiness_probe[0].path == "/api/health",
      azurerm_container_app.appliance.template[0].container[0].liveness_probe[0].port == 8080,
    ])
    error_message = "the appliance is probed on GET /api/health, port 8080"
  }
  assert {
    condition = alltrue([
      azurerm_container_app.azure_mcp.template[0].container[0].startup_probe[0].path == "/health",
      azurerm_container_app.azure_mcp.template[0].container[0].liveness_probe[0].path == "/health",
      azurerm_container_app.azure_mcp.template[0].container[0].readiness_probe[0].path == "/health",
      azurerm_container_app.azure_mcp.template[0].container[0].liveness_probe[0].port == 8080,
    ])
    error_message = "the Azure MCP app is probed on GET /health, port 8080"
  }
}

# The Azure MCP container: the image's own start command, the flags as arguments, never a --dangerously switch.
run "azure_mcp_arguments" {
  command = plan
  assert {
    condition     = azurerm_container_app.azure_mcp.template[0].container[0].args == tolist(jsondecode(file("azure-mcp-args.json")))
    error_message = "the container arguments are azure-mcp-args.json, in order"
  }
  assert {
    condition     = azurerm_container_app.azure_mcp.template[0].container[0].command == null
    error_message = "the command stays empty: the image's own start command is kept (ADR 0008, decision 1.3)"
  }
  assert {
    condition     = slice(output.azure_mcp_args, 0, 4) == ["--transport", "http", "--outgoing-auth-strategy", "UseHostingEnvironmentIdentity"]
    error_message = "HTTP transport and the hosting environment's identity come first"
  }
  assert {
    condition     = contains(output.azure_mcp_args, "--read-only")
    error_message = "the server must run read-only"
  }
  assert {
    condition     = length([for a in output.azure_mcp_args : a if startswith(a, "--dangerously")]) == 0
    error_message = "no --dangerously switch"
  }
}

# Identity: Reader for the Azure MCP identity on the listed scopes only; nothing for the appliance.
run "reader_only_and_only_for_azure_mcp" {
  command = plan
  variables {
    reader_scopes = [
      "/subscriptions/00000000-0000-0000-0000-000000000001",
      "/subscriptions/00000000-0000-0000-0000-000000000006/resourceGroups/hcw-sample-rg",
    ]
  }
  assert {
    condition     = length(azurerm_role_assignment.reader) == 2
    error_message = "one Reader assignment per scope"
  }
  assert {
    condition     = alltrue([for a in azurerm_role_assignment.reader : a.role_definition_name == "Reader" && a.principal_type == "ServicePrincipal"])
    error_message = "the only Azure role is Reader"
  }
  assert {
    condition     = toset(keys(azurerm_role_assignment.reader)) == toset(["/subscriptions/00000000-0000-0000-0000-000000000001", "/subscriptions/00000000-0000-0000-0000-000000000006/resourcegroups/hcw-sample-rg"])
    error_message = "the scopes are the listed ones, lower-cased"
  }
  assert {
    condition     = output.appliance_settings.CC_PARTLY_READ_SUBSCRIPTION_IDS == "00000000-0000-0000-0000-000000000006"
    error_message = "the appliance is told which subscription it sees only a part of"
  }
}

# The settings each container receives: exactly these names, identifiers only.
run "container_settings" {
  command = plan
  assert {
    condition = toset(keys(output.appliance_settings)) == toset([
      "PORT", "CC_AUTH_MODE", "CC_ENTRA_TENANT_ID", "CC_ENTRA_AUDIENCE", "CC_ALLOWED_HOSTS",
      "CC_AZMCP_MODE", "CC_AZMCP_URL", "CC_AZMCP_AUTH", "CC_AZMCP_AUDIENCE", "CC_AZMCP_IDENTITY_CLIENT_ID",
    ])
    error_message = "the appliance receives the hosted-connection settings of ADR 0008 (decision 3.2), its own sign-in and its port, and nothing else"
  }
  # CC_AZMCP_URL is the Azure MCP app's own address, which Azure decides at apply time, so a plan cannot compare it.
  assert {
    condition = alltrue([
      output.appliance_settings.PORT == "8080",
      output.appliance_settings.CC_AUTH_MODE == "entra",
      output.appliance_settings.CC_ENTRA_TENANT_ID == "00000000-0000-0000-0000-000000000002",
      output.appliance_settings.CC_ENTRA_AUDIENCE == "api://00000000-0000-0000-0000-000000000003",
      output.appliance_settings.CC_ALLOWED_HOSTS == "ca-cc-appliance-prod-smp-01.internal.hcw-sample-env.example.test",
      output.appliance_settings.CC_AZMCP_MODE == "http",
      output.appliance_settings.CC_AZMCP_AUTH == "managed-identity",
      output.appliance_settings.CC_AZMCP_AUDIENCE == "api://00000000-0000-0000-0000-000000000004",
      output.appliance_settings.CC_AZMCP_IDENTITY_CLIENT_ID == "00000000-0000-0000-0000-000000000011",
    ])
    error_message = "each setting carries the value config.py expects"
  }
  assert {
    condition     = length([for k in keys(output.appliance_settings) : k if startswith(k, "AZURE_")]) == 0
    error_message = "the appliance is given no AZURE_* variable (ADR 0008, decision 2.5)"
  }
  assert {
    condition = output.azure_mcp_settings == {
      ASPNETCORE_URLS         = "http://+:8080"
      AZURE_CLIENT_ID         = "00000000-0000-0000-0000-000000000011"
      AZURE_TOKEN_CREDENTIALS = "managedidentitycredential"
      AzureAd__Instance       = "https://login.microsoftonline.com/"
      AzureAd__TenantId       = "00000000-0000-0000-0000-000000000002"
      AzureAd__ClientId       = "00000000-0000-0000-0000-000000000004"
    }
    error_message = "the Azure MCP container receives its identity and the three AzureAd settings, and with telemetry on nothing about telemetry"
  }
  assert {
    condition     = startswith(output.azure_mcp_telemetry, "on")
    error_message = "telemetry is on by default (owner decision 2026-12-18)"
  }
}

run "telemetry_can_be_turned_off" {
  command = plan
  variables {
    azure_mcp_telemetry_enabled = false
  }
  assert {
    condition     = output.azure_mcp_settings.AZURE_MCP_COLLECT_TELEMETRY == "false"
    error_message = "azure_mcp_telemetry_enabled = false sets AZURE_MCP_COLLECT_TELEMETRY=false"
  }
  assert {
    condition     = startswith(output.azure_mcp_telemetry, "off")
    error_message = "the output says telemetry is off"
  }
}

run "https_redirection_setting_is_off_unless_asked_for" {
  command = plan
  variables {
    azure_mcp_disable_https_redirection = true
  }
  assert {
    condition     = output.azure_mcp_settings.AZURE_MCP_DANGEROUSLY_DISABLE_HTTPS_REDIRECTION == "true"
    error_message = "the fallback setting is passed only when asked for"
  }
}

# The app registration: one application role, the appliance's identity is its only assignee, no credential.
run "app_registration_and_role_assignment" {
  command = plan
  assert {
    condition     = one(azuread_application.azure_mcp.app_role[*].value) == "Mcp.Tools.ReadWrite.All"
    error_message = "the registration defines the application role Azure MCP Server 3.0.0 checks"
  }
  assert {
    condition     = one(azuread_application.azure_mcp.app_role[*].allowed_member_types) == toset(["Application"])
    error_message = "the role is for applications (a managed identity), not for people"
  }
  assert {
    condition     = azuread_application.azure_mcp.sign_in_audience == "AzureADMyOrg"
    error_message = "one directory only"
  }
  assert {
    condition     = azuread_service_principal.azure_mcp.app_role_assignment_required == true
    error_message = "only an assigned identity can obtain a token for the Azure MCP app"
  }
  assert {
    condition     = azuread_app_role_assignment.appliance.app_role_id == one(azuread_application.azure_mcp.app_role[*].id)
    error_message = "the appliance's identity is assigned that role"
  }
  assert {
    condition     = azuread_app_role_assignment.appliance.principal_object_id == "00000000-0000-0000-0000-000000000012"
    error_message = "the assignee is the appliance's managed identity"
  }
  assert {
    condition     = output.azure_mcp_audience == "api://00000000-0000-0000-0000-000000000004"
    error_message = "the audience is api:// and the registration's client id"
  }
}

# image_ref: a digest only.
run "a_tag_is_refused" {
  command = plan
  variables {
    image_ref = "docker.io/hybridcloudworks/img-cc-appliance-app:latest"
  }
  expect_failures = [var.image_ref]
}

run "a_version_tag_is_refused" {
  command = plan
  variables {
    image_ref = "docker.io/hybridcloudworks/img-cc-appliance-app:v0.1.2"
  }
  expect_failures = [var.image_ref]
}

run "another_repository_is_refused" {
  command = plan
  variables {
    image_ref = "docker.io/hcw-sample/other@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  }
  expect_failures = [var.image_ref]
}

run "an_azure_mcp_tag_is_refused" {
  command = plan
  variables {
    azure_mcp_image_ref = "mcr.microsoft.com/azure-sdk/azure-mcp:3.0.0"
  }
  expect_failures = [var.azure_mcp_image_ref]
}

run "no_reader_scope_is_refused" {
  command = plan
  variables {
    reader_scopes = []
  }
  expect_failures = [var.reader_scopes]
}

run "a_scope_that_is_not_a_subscription_or_resource_group_is_refused" {
  command = plan
  variables {
    reader_scopes = ["/providers/Microsoft.Management/managementGroups/hcw-sample-mg"]
  }
  expect_failures = [var.reader_scopes]
}

# Opening the appliance (ADR 0009): to the listed addresses only, never the Azure MCP app, never without a person who may
# sign in, and never to a wide range.
run "open_to_the_listed_addresses_only" {
  command = plan
  variables {
    appliance_auth_audience     = null
    sign_in_user_object_ids     = ["00000000-0000-0000-0000-000000000021"]
    appliance_allowed_ip_ranges = ["203.0.113.7/32", "198.51.100.0/24"]
  }
  assert {
    condition     = azurerm_container_app.appliance.ingress[0].external_enabled && !azurerm_container_app.azure_mcp.ingress[0].external_enabled
    error_message = "the appliance opens and the Azure MCP app stays internal"
  }
  assert {
    condition     = [for r in azurerm_container_app.appliance.ingress[0].ip_security_restriction : "${r.action} ${r.ip_address_range}"] == ["Allow 203.0.113.7/32", "Allow 198.51.100.0/24"]
    error_message = "every listed range is an Allow rule and there is no other rule"
  }
  assert {
    condition     = output.appliance_settings.CC_ALLOWED_HOSTS == "ca-cc-appliance-prod-smp-01.hcw-sample-env.example.test" && output.appliance_settings.CC_AUTH_MODE == "entra" && output.appliance_fqdn == output.appliance_settings.CC_ALLOWED_HOSTS
    error_message = "it answers on its outside name and sign-in stays on"
  }
  assert {
    condition     = length(azuread_application.client) == 1 && length(azuread_application_pre_authorized.client) == 1 && azuread_application.client[0].public_client[0].redirect_uris == toset(["http://localhost"])
    error_message = "one public client, whose program answers to this computer only"
  }
  assert {
    condition     = azuread_application.client[0].single_page_application[0].redirect_uris == toset(["https://ca-cc-appliance-prod-smp-01.hcw-sample-env.example.test/"]) && output.web_page == "https://ca-cc-appliance-prod-smp-01.hcw-sample-env.example.test/"
    error_message = "the web page signs in on the appliance's own address only"
  }
  assert {
    condition     = output.appliance_settings.CC_WEB_CLIENT_ID == azuread_application.client[0].client_id && output.appliance_settings.CC_WEB_SUBSCRIPTION_IDS == "00000000-0000-0000-0000-000000000001"
    error_message = "the page signs in with that client and reads the subscriptions the identity may read"
  }
}

run "closed_by_default_and_without_a_client" {
  command = plan
  assert {
    condition     = length(azurerm_container_app.appliance.ingress[0].ip_security_restriction) == 0 && length(azuread_application.client) == 0 && output.web_page == null && !contains(keys(output.appliance_settings), "CC_WEB_CLIENT_ID")
    error_message = "no address listed: internal, no rule, no client registration, no web page"
  }
}

run "an_open_appliance_nobody_can_sign_in_to_is_refused" {
  command = plan
  variables {
    appliance_auth_audience     = null
    appliance_allowed_ip_ranges = ["203.0.113.7/32"]
  }
  expect_failures = [azurerm_container_app.appliance]
}

run "opening_with_a_registration_made_by_hand_is_refused" {
  command = plan
  variables {
    sign_in_user_object_ids     = ["00000000-0000-0000-0000-000000000021"]
    appliance_allowed_ip_ranges = ["203.0.113.7/32"]
  }
  expect_failures = [azurerm_container_app.appliance]
}

run "opening_to_everyone_is_refused" {
  command = plan
  variables {
    appliance_allowed_ip_ranges = ["0.0.0.0/0"]
  }
  expect_failures = [var.appliance_allowed_ip_ranges]
}

# The HCW naming convention and the seven-tag contract, and one resource group for everything.
run "names_tags_and_one_resource_group" {
  command = plan
  assert {
    condition     = azurerm_resource_group.app.name == "rg-cont-cc-prod-smp"
    error_message = "the resource group is rg-<segment>-<workload>-<environment>-<region>, with no instance number"
  }
  assert {
    condition = [
      azurerm_log_analytics_workspace.app.name,
      azurerm_container_app_environment.app.name,
      azurerm_user_assigned_identity.appliance.name,
      azurerm_user_assigned_identity.azure_mcp.name,
      azurerm_container_app.appliance.name,
      azurerm_container_app.azure_mcp.name,
      ] == [
      "log-cc-appliance-prod-smp-01",
      "cae-cc-appliance-prod-smp-01",
      "id-cc-appliance-prod-smp-01",
      "id-cc-azmcp-prod-smp-01",
      "ca-cc-appliance-prod-smp-01",
      "ca-cc-azmcp-prod-smp-01",
    ]
    error_message = "every other name is <type>-<workload>-<purpose>-<environment>-<region>-01"
  }
  assert {
    condition = alltrue([for g in [
      azurerm_log_analytics_workspace.app.resource_group_name,
      azurerm_container_app_environment.app.resource_group_name,
      azurerm_user_assigned_identity.appliance.resource_group_name,
      azurerm_user_assigned_identity.azure_mcp.resource_group_name,
      azurerm_container_app.appliance.resource_group_name,
      azurerm_container_app.azure_mcp.resource_group_name,
    ] : g == azurerm_resource_group.app.name])
    error_message = "everything is in the one resource group"
  }
  assert {
    condition = alltrue([for t in [
      azurerm_resource_group.app.tags,
      azurerm_log_analytics_workspace.app.tags,
      azurerm_container_app_environment.app.tags,
      azurerm_user_assigned_identity.appliance.tags,
      azurerm_user_assigned_identity.azure_mcp.tags,
      azurerm_container_app.appliance.tags,
      azurerm_container_app.azure_mcp.tags,
    ] : length(setsubtract(["workload", "environment", "owner", "costCenter", "managedBy", "criticality", "dataClassification"], keys(t))) == 0])
    error_message = "every resource carries the seven tags"
  }
}

run "an_environment_word_outside_the_convention_is_refused" {
  command = plan
  variables {
    environment = "demo"
  }
  expect_failures = [var.environment]
}

# The appliance's own sign-in: made here unless the owner supplies one, for the listed people only.
run "sign_in_is_created_when_no_audience_is_given" {
  command = plan
  variables {
    appliance_auth_audience = null
    sign_in_user_object_ids = ["00000000-0000-0000-0000-000000000021"]
  }
  assert {
    condition     = output.appliance_settings.CC_ENTRA_AUDIENCE == "api://00000000-0000-0000-0000-000000000004 00000000-0000-0000-0000-000000000004"
    error_message = "the appliance accepts tokens for the registration made here, by address and by client id"
  }
  assert {
    condition     = azuread_application.sign_in[0].sign_in_audience == "AzureADMyOrg" && azuread_service_principal.sign_in[0].app_role_assignment_required
    error_message = "single tenant, and only assigned people get a token"
  }
  assert {
    condition     = one(one(azuread_application.sign_in[0].api[*]).oauth2_permission_scope[*].value) == "access_as_user"
    error_message = "the scope the human-only tools need"
  }
  assert {
    condition     = keys(azuread_app_role_assignment.sign_in_user) == ["00000000-0000-0000-0000-000000000021"]
    error_message = "exactly the listed people"
  }
}

run "a_supplied_audience_creates_no_sign_in" {
  command = plan
  assert {
    condition     = length(azuread_application.sign_in) + length(azuread_service_principal.sign_in) + length(azuread_app_role_assignment.sign_in_user) == 0
    error_message = "the owner's own registration is used as it is"
  }
}

# Keeping the records, and the timed reading: both off unless asked for.
run "records_are_in_memory_only_by_default" {
  command = plan
  assert {
    condition     = length(azurerm_storage_account.records) + length(azurerm_storage_container.records) + length(azurerm_storage_management_policy.records) + length(azurerm_role_assignment.records) == 0 && output.records_kept_in == null
    error_message = "no storage account, and no Azure role for the appliance's identity, unless keep_records is true"
  }
}

run "kept_records" {
  command = plan
  variables {
    keep_records = true
  }
  assert {
    condition     = can(regex("^stccappprodsmp[0-9a-f]{6}$", azurerm_storage_account.records[0].name)) && output.records_kept_in == azurerm_storage_account.records[0].name
    error_message = "the account is named after the deployment, with a suffix that makes it unique"
  }
  assert {
    condition = alltrue([
      azurerm_storage_account.records[0].account_kind == "StorageV2",
      azurerm_storage_account.records[0].account_tier == "Standard",
      azurerm_storage_account.records[0].account_replication_type == "LRS",
      azurerm_storage_account.records[0].min_tls_version == "TLS1_2",
      azurerm_storage_account.records[0].https_traffic_only_enabled,
      !azurerm_storage_account.records[0].shared_access_key_enabled,
      !azurerm_storage_account.records[0].local_user_enabled,
      !azurerm_storage_account.records[0].allow_nested_items_to_be_public,
      azurerm_storage_container.records[0].container_access_type == "private",
    ])
    error_message = "one cheap copy, TLS 1.2, no account key, nothing public"
  }
  assert {
    condition     = azurerm_storage_account.records[0].blob_properties[0].versioning_enabled && azurerm_storage_account.records[0].blob_properties[0].delete_retention_policy[0].days == 7 && azurerm_storage_management_policy.records[0].rule[0].actions[0].version[0].delete_after_days_since_creation == 7
    error_message = "older versions and deleted files are there for a week, and no longer"
  }
  assert {
    condition     = azurerm_storage_account.records[0].resource_group_name == azurerm_resource_group.app.name && azurerm_storage_account.records[0].tags == azurerm_resource_group.app.tags
    error_message = "it is in the one resource group and carries the seven tags"
  }
  assert {
    condition     = azurerm_role_assignment.records[0].role_definition_name == "Storage Blob Data Contributor" && azurerm_role_assignment.records[0].principal_id == azurerm_user_assigned_identity.appliance.principal_id
    error_message = "the appliance's identity may read and write its records"
  }
  assert {
    condition     = endswith(azurerm_role_assignment.records[0].scope, "/blobServices/default/containers/records")
    error_message = "in that one container only, never the account"
  }
  assert {
    condition     = output.appliance_settings.CC_RECORDS_BLOB_URL == "https://${azurerm_storage_account.records[0].name}.blob.core.windows.net/records/ledger.json" && output.appliance_settings.CC_RECORDS_IDENTITY_CLIENT_ID == "00000000-0000-0000-0000-000000000011"
    error_message = "the appliance is told where, and which identity to use"
  }
  assert {
    condition     = !contains(keys(output.appliance_settings), "CC_READ_EVERY_HOURS")
    error_message = "keeping the records does not start the timed reading"
  }
}

# The longest environment word and region code still make a name Azure accepts.
run "the_longest_account_name_fits" {
  command = plan
  variables {
    keep_records   = true
    environment    = "stage"
    location_short = "sample"
  }
  assert {
    condition     = length(azurerm_storage_account.records[0].name) <= 24
    error_message = "a storage account name has 24 characters at most"
  }
}

run "timed_reading_while_closed" {
  command = plan
  variables {
    read_every_hours = 12
  }
  assert {
    condition     = output.appliance_settings.CC_READ_EVERY_HOURS == "12" && output.appliance_settings.CC_WEB_SUBSCRIPTION_IDS == "00000000-0000-0000-0000-000000000001" && !contains(keys(output.appliance_settings), "CC_WEB_CLIENT_ID")
    error_message = "it reads the subscriptions the identity may read, with no web page needed"
  }
  assert {
    condition     = !contains(keys(output.appliance_settings), "CC_PARTLY_READ_SUBSCRIPTION_IDS")
    error_message = "a subscription that is read whole is not called partly read"
  }
}

run "half_an_hour_is_refused" {
  command = plan
  variables {
    read_every_hours = 0.5
  }
  expect_failures = [var.read_every_hours]
}

run "more_than_a_week_is_refused" {
  command = plan
  variables {
    read_every_hours = 169
  }
  expect_failures = [var.read_every_hours]
}
