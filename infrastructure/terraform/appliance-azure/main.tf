# Cloud Crawler appliance on Azure (ADR 0008, decisions 1, 2 and 6): one Container Apps environment that holds two
# container apps and nothing else, plus one storage account when the records are kept (records.tf).
#   ca-cc-appliance-*  this repository's image, by digest. Its identity (id-cc-appliance-*) cannot read Azure. It holds
#                      the application role on the Azure MCP server's app registration (auth.tf) and, with
#                      keep_records, read and write on the one storage container its records are in (records.tf).
#   ca-cc-azmcp-*      Microsoft's Azure MCP Server 3.0.0 image, by digest, unchanged. Its identity (id-cc-azmcp-*) has
#                      the built-in Reader role on each scope in reader_scopes, and nothing else.
# The Azure MCP app has internal ingress only (reachable from the appliance, not from outside the environment). So has the
# appliance, unless appliance_allowed_ip_ranges lists addresses: then those, and no others, can reach it (ADR 0009).
# One replica each, and health probes. No virtual network, no database, no registry credential (both images are public).
#
# No secret is created, read or stored: no password or certificate on the app registration, no `secret` block on
# either app, no sensitive output. The state holds identifiers (client ids, object ids, resource ids) and, with
# keep_records, the storage account's keys, which are switched off and open nothing.
#
# Validated and tested in CI with mocked providers (no sign-in). `terraform apply` is the owner's step after reading
# the plan (https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/).
# Pattern: the Cloud Assessor App's appliance-azure root.
terraform {
  # 1.11 for the tests: tests/hosted_run.tftest.hcl uses `override_during = plan`.
  required_version = ">= 1.11.0"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    azuread = { source = "hashicorp/azuread", version = "~> 3.0" }
  }
}

# The subscription the resources are created in comes from the environment variable ARM_SUBSCRIPTION_ID (the runbook
# sets it), so no subscription id is written in a file.
provider "azurerm" {
  # The storage account's keys are switched off (records.tf), so Terraform signs in instead, and it does not look inside.
  # The provider still writes the keys Azure gives it into the state. They open nothing, but keep the state file private.
  storage_use_azuread = true
  features {
    storage {
      data_plane_available = false
    }
    # Removing the deployment removes the logs too, instead of keeping the workspace recoverable for 14 days.
    log_analytics_workspace {
      permanently_delete_on_destroy = true
    }
  }
}

# The directory the app registration is created in. Naming it here makes a plan against the wrong directory fail
# instead of creating the registration somewhere unexpected.
provider "azuread" {
  tenant_id = var.tenant_id
}

locals {
  suffix = "${var.environment}-${var.location_short}"

  # The seven tags of the HCW IaC repository standard, then two of this application's own. var.tags overrides any.
  tags = merge(
    {
      workload           = "cc"
      environment        = var.environment
      owner              = "platform"
      costCenter         = "content-platform"
      managedBy          = "terraform"
      criticality        = "low"
      dataClassification = "internal"
      application        = "cloud-crawler"
      component          = "appliance"
    },
    var.tags,
  )

  # Normalised once: Azure compares scopes without regard to letter case, and toset() does not.
  reader_scopes = toset([for s in var.reader_scopes : lower(s)])
  # Azure lists the groups an identity may read as if there were no others, so the appliance is told where that is so.
  partly_read = sort(setsubtract(
    [for s in local.reader_scopes : split("/", s)[2]],
    [for s in local.reader_scopes : split("/", s)[2] if length(split("/", s)) == 3],
  ))

  # What follows `server start` in the Azure MCP container. The list is written once, in
  # src/cloud_crawler_appliance/mcp_host/contract.py (http_server_args); azure-mcp-args.json is its copy for
  # Terraform, and tests/unit/test_terraform_appliance.py fails when the two differ.
  azure_mcp_args = jsondecode(file("${path.module}/azure-mcp-args.json"))

  appliance_app_name = "ca-cc-appliance-${local.suffix}-01"
  azure_mcp_app_name = "ca-cc-azmcp-${local.suffix}-01"

  # Open to the listed addresses, or to nobody outside the environment (ADR 0009).
  appliance_external = length(var.appliance_allowed_ip_ranges) > 0

  # An app is named <app>.<the environment's domain>, with ".internal" in between while its ingress is internal. Worked
  # out here because an app cannot read its own address while it is being created.
  appliance_fqdn = "${local.appliance_app_name}${local.appliance_external ? "" : ".internal"}.${azurerm_container_app_environment.app.default_domain}"

  # The settings of the hosted connection (ADR 0008, decision 3.2), exactly the names config.py reads. None is a
  # secret. The appliance is given no AZURE_* variable at all (decision 2.5).
  appliance_env = merge({
    PORT                        = "8080"
    CC_AUTH_MODE                = "entra"
    CC_ENTRA_TENANT_ID          = var.tenant_id
    CC_ENTRA_AUDIENCE           = local.appliance_auth_audience
    CC_ALLOWED_HOSTS            = local.appliance_fqdn
    CC_AZMCP_MODE               = "http"
    CC_AZMCP_URL                = "https://${azurerm_container_app.azure_mcp.ingress[0].fqdn}/"
    CC_AZMCP_AUTH               = "managed-identity"
    CC_AZMCP_AUDIENCE           = local.azure_mcp_audience
    CC_AZMCP_IDENTITY_CLIENT_ID = azurerm_user_assigned_identity.appliance.client_id
    },
    # The web page (ADR 0010) exists only while the appliance is open: nobody could reach it otherwise.
    local.appliance_external && local.create_sign_in ? {
      CC_WEB_CLIENT_ID = azuread_application.client[0].client_id
    } : {},
    # What the page and the timed reading read.
    (local.appliance_external && local.create_sign_in) || var.read_every_hours > 0 ? {
      CC_WEB_SUBSCRIPTION_IDS = join(" ", sort(distinct([for s in local.reader_scopes : split("/", s)[2]])))
    } : {},
    length(local.partly_read) > 0 ? {
      CC_PARTLY_READ_SUBSCRIPTION_IDS = join(" ", local.partly_read)
    } : {},
    var.read_every_hours > 0 ? {
      CC_READ_EVERY_HOURS = tostring(var.read_every_hours)
    } : {},
    var.keep_records ? {
      CC_RECORDS_BLOB_URL           = "https://${local.records_account}.blob.core.windows.net/${local.records_container}/ledger.json"
      CC_RECORDS_IDENTITY_CLIENT_ID = azurerm_user_assigned_identity.appliance.client_id
    } : {},
  )

  # What the Azure MCP container is told. Identifiers and switches only.
  azure_mcp_env = merge(
    {
      ASPNETCORE_URLS         = "http://+:8080"
      AZURE_CLIENT_ID         = azurerm_user_assigned_identity.azure_mcp.client_id
      AZURE_TOKEN_CREDENTIALS = "managedidentitycredential"
      AzureAd__Instance       = "https://${var.entra_authority_host}/"
      AzureAd__TenantId       = var.tenant_id
      AzureAd__ClientId       = azuread_application.azure_mcp.client_id
    },
    # Telemetry to Microsoft stays on unless the owner turns it off (ADR 0008, owner decision 2026-12-18). The variable
    # is only set to say "off"; left unset, the server's own default applies.
    var.azure_mcp_telemetry_enabled ? {} : { AZURE_MCP_COLLECT_TELEMETRY = "false" },
    # Off by default. See the variable's description before turning it on.
    var.azure_mcp_disable_https_redirection ? { AZURE_MCP_DANGEROUSLY_DISABLE_HTTPS_REDIRECTION = "true" } : {},
  )
}

# Names follow the HCW naming convention (https://docs.hybridcloudworks.com/standards/naming-convention/):
# rg-<segment>-<workload>-<environment>-<region> with no instance number for the group ("cont" is Containers), and
# <type>-<workload>-<purpose>-<environment>-<region>-01 for what is in it. Every Azure resource this folder creates is
# in this one group. The Reader assignments and the app registration cannot be: Azure keeps the first on the scope it
# grants and the second in the directory.
resource "azurerm_resource_group" "app" {
  name     = "rg-cont-cc-${local.suffix}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_log_analytics_workspace" "app" {
  name                = "log-cc-appliance-${local.suffix}-01"
  location            = var.location
  resource_group_name = azurerm_resource_group.app.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

# Consumption environment: no virtual network, and only the pay-per-use profile Azure adds by itself. It is written out
# because Terraform would otherwise try to take it away again at every later change. It holds the two apps below and nothing else,
# which is what makes "internal ingress" mean "only the other app can call this one".
resource "azurerm_container_app_environment" "app" {
  name                       = "cae-cc-appliance-${local.suffix}-01"
  location                   = var.location
  resource_group_name        = azurerm_resource_group.app.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.app.id
  tags                       = local.tags

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

# The identity that reads Azure. Attached to the Azure MCP app only.
resource "azurerm_user_assigned_identity" "azure_mcp" {
  name                = "id-cc-azmcp-${local.suffix}-01"
  location            = var.location
  resource_group_name = azurerm_resource_group.app.name
  tags                = local.tags
}

# The appliance's own identity. Attached to the appliance app only. It cannot read Azure: its
# one Azure role, and only with keep_records, is on the container its records are in (records.tf).
resource "azurerm_user_assigned_identity" "appliance" {
  name                = "id-cc-appliance-${local.suffix}-01"
  location            = var.location
  resource_group_name = azurerm_resource_group.app.name
  tags                = local.tags
}

# Reader on each listed scope, for the Azure MCP identity only: read the configuration of resources, nothing else
# (no write, no data, no secrets, no cost data).
resource "azurerm_role_assignment" "reader" {
  for_each             = local.reader_scopes
  scope                = each.value
  role_definition_name = "Reader"
  principal_id         = azurerm_user_assigned_identity.azure_mcp.principal_id
  principal_type       = "ServicePrincipal"
}

# Microsoft's Azure MCP Server 3.0.0, unchanged. The image's own start command is kept (`command` is not set) and the
# flags arrive as arguments, the way Microsoft's sample does (ADR 0008, decision 1.3).
resource "azurerm_container_app" "azure_mcp" {
  name                         = local.azure_mcp_app_name
  container_app_environment_id = azurerm_container_app_environment.app.id
  resource_group_name          = azurerm_resource_group.app.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  lifecycle {
    precondition {
      condition     = length([for a in local.azure_mcp_args : a if startswith(a, "--dangerously")]) == 0
      error_message = "azure-mcp-args.json holds a --dangerously switch. A hosted Azure MCP Server is never started with one (ADR 0008, decision 1.4)."
    }
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.azure_mcp.id]
  }

  # Internal: only the appliance, the other app in this environment, can reach it. The platform ends TLS; the
  # container listens on plain HTTP 8080 behind it, and plain HTTP from callers is not accepted.
  ingress {
    external_enabled           = false
    allow_insecure_connections = false
    target_port                = 8080
    transport                  = "http"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    # One copy, always on: scaled to zero, the first call of a run would meet a server that is still starting.
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "azure-mcp"
      image  = var.azure_mcp_image_ref
      args   = local.azure_mcp_args
      cpu    = 0.5
      memory = "1Gi"

      # GET /health answers 200 without a token while incoming sign-in is on (ADR 0008, fact 6).
      startup_probe {
        transport               = "HTTP"
        path                    = "/health"
        port                    = 8080
        interval_seconds        = 5
        failure_count_threshold = 24
      }
      liveness_probe {
        transport        = "HTTP"
        path             = "/health"
        port             = 8080
        interval_seconds = 30
      }
      readiness_probe {
        transport = "HTTP"
        path      = "/health"
        port      = 8080
      }

      dynamic "env" {
        for_each = local.azure_mcp_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
}

# This repository's image, by digest.
resource "azurerm_container_app" "appliance" {
  # It reads its records when it starts, so its access to them comes first.
  depends_on = [azurerm_role_assignment.records]

  name                         = local.appliance_app_name
  container_app_environment_id = azurerm_container_app_environment.app.id
  resource_group_name          = azurerm_resource_group.app.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags

  lifecycle {
    # Open only with the registration made here, which gives tokens to the listed people and nobody else. Terraform cannot
    # see whether a registration made by hand does (ADR 0009).
    precondition {
      condition     = !local.appliance_external || (local.create_sign_in && length(var.sign_in_user_object_ids) > 0)
      error_message = "appliance_allowed_ip_ranges opens the appliance, but nothing says who may sign in. List at least one person in sign_in_user_object_ids, and leave appliance_auth_audience unset."
    }
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.appliance.id]
  }

  ingress {
    external_enabled           = local.appliance_external
    allow_insecure_connections = false
    target_port                = 8080
    transport                  = "http"
    # With an Allow rule present, Container Apps refuses every address that matches none.
    dynamic "ip_security_restriction" {
      for_each = var.appliance_allowed_ip_ranges
      content {
        name             = "allow-${ip_security_restriction.key + 1}"
        description      = "Listed in appliance_allowed_ip_ranges (ADR 0009)."
        action           = "Allow"
        ip_address_range = ip_security_restriction.value
      }
    }
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    # Exactly one copy: each copy works on the ledger in its own memory. During an update the old and the new one run
    # side by side for a moment; records.py keeps them from overwriting each other's records.
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "appliance"
      image  = var.image_ref
      cpu    = 0.5
      memory = "1Gi"

      # Container Apps ignores the Dockerfile's HEALTHCHECK; these probes carry it. /api/health needs no token.
      startup_probe {
        transport               = "HTTP"
        path                    = "/api/health"
        port                    = 8080
        interval_seconds        = 5
        failure_count_threshold = 24
      }
      liveness_probe {
        transport        = "HTTP"
        path             = "/api/health"
        port             = 8080
        interval_seconds = 30
      }
      readiness_probe {
        transport = "HTTP"
        path      = "/api/health"
        port      = 8080
      }

      dynamic "env" {
        for_each = local.appliance_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
}
