# Where the appliance keeps its records across a restart, when keep_records is true: one storage account, in the same
# resource group, with one private container that holds one file. Only the appliance's own identity can read or write it,
# and only that container; there is no account key and no shared link that would open it.

locals {
  # Azure account names are unique worldwide, 24 characters at most and take no hyphen, so this is the convention's name
  # without them, and with six characters worked out from the directory and the deployment instead of "01". They are the
  # same at every plan.
  records_account   = "stccapp${var.environment}${var.location_short}${substr(sha256("${lower(var.tenant_id)}/${local.suffix}"), 0, 6)}"
  records_container = "records"
}

resource "azurerm_storage_account" "records" {
  count                    = var.keep_records ? 1 : 0
  name                     = local.records_account
  location                 = var.location
  resource_group_name      = azurerm_resource_group.app.name
  account_kind             = "StorageV2"
  account_tier             = "Standard"
  account_replication_type = "LRS"
  tags                     = local.tags

  min_tls_version                  = "TLS1_2"
  https_traffic_only_enabled       = true
  shared_access_key_enabled        = false
  default_to_oauth_authentication  = true
  local_user_enabled               = false
  allow_nested_items_to_be_public  = false
  cross_tenant_replication_enabled = false
  # The Consumption environment has no virtual network, so the appliance comes from a public address like any other
  # caller. What protects the records is that every request needs a token of an identity that holds the role below.
  public_network_access_enabled = true

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }
}

# Every save leaves the content before it as an older version. Those are for undoing a mistake, so a week of them is
# enough; without this rule they would pile up for as long as the account exists.
resource "azurerm_storage_management_policy" "records" {
  count              = var.keep_records ? 1 : 0
  storage_account_id = azurerm_storage_account.records[0].id
  rule {
    name    = "drop-older-versions"
    enabled = true
    filters {
      blob_types = ["blockBlob"]
    }
    actions {
      version {
        delete_after_days_since_creation = 7
      }
    }
  }
}

# storage_account_id (not the account's name) has Azure Resource Manager create it, so whoever deploys needs no access to
# what is stored.
resource "azurerm_storage_container" "records" {
  count                 = var.keep_records ? 1 : 0
  name                  = local.records_container
  storage_account_id    = azurerm_storage_account.records[0].id
  container_access_type = "private"
}

# Read and write what is in this one container. The appliance waits for it (main.tf); Azure can still take some minutes
# to act on a new role, and the appliance keeps asking meanwhile.
resource "azurerm_role_assignment" "records" {
  count                = var.keep_records ? 1 : 0
  scope                = azurerm_storage_container.records[0].id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.appliance.principal_id
  principal_type       = "ServicePrincipal"
}
