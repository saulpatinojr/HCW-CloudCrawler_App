# Inputs. The ones without a default are the owner's to fill in (terraform.tfvars.example shows the shape). Nothing
# here names a real tenant, subscription, region or address.

variable "image_ref" {
  type        = string
  description = "The appliance image by digest: docker.io/hybridcloudworks/img-cc-appliance-app@sha256:<digest>, as printed by the publish-images run for the release. No default, and a tag is refused, so a plan can never deploy a floating tag."
  validation {
    condition     = can(regex("^docker\\.io/hybridcloudworks/img-cc-appliance-app@sha256:[0-9a-f]{64}$", var.image_ref))
    error_message = "image_ref must be docker.io/hybridcloudworks/img-cc-appliance-app@sha256:<64 lowercase hex>. A tag (for example :latest or :v0.1.2) is not accepted."
  }
}

# Keep the default on one line: scripts/check-versions.sh reads it and compares it with
# infrastructure/docker/versions.env (AZURE_MCP_IMAGE and AZURE_MCP_IMAGE_DIGEST). Change the two together.
variable "azure_mcp_image_ref" {
  type        = string
  description = "Microsoft's Azure MCP Server 3.0.0 image by digest (ADR 0001, ADR 0008 decision 1.2). The default is the pin recorded in infrastructure/docker/versions.env; leave it unless that pin moves in a reviewed change."
  default     = "mcr.microsoft.com/azure-sdk/azure-mcp@sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa"
  validation {
    condition     = can(regex("^mcr\\.microsoft\\.com/azure-sdk/azure-mcp@sha256:[0-9a-f]{64}$", var.azure_mcp_image_ref))
    error_message = "azure_mcp_image_ref must be mcr.microsoft.com/azure-sdk/azure-mcp@sha256:<64 lowercase hex>."
  }
}

variable "tenant_id" {
  type        = string
  description = "The Microsoft Entra directory (tenant) id. The Azure MCP server's app registration is created in it, and both apps accept tokens from it only."
  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.tenant_id))
    error_message = "tenant_id must be a GUID."
  }
}

variable "reader_scopes" {
  type        = list(string)
  description = "The subscriptions (or resource groups) the Azure MCP identity may read, each with the built-in Reader role: /subscriptions/<guid> or /subscriptions/<guid>/resourceGroups/<name>. Nothing else is granted."
  validation {
    condition     = length(var.reader_scopes) > 0 && alltrue([for s in var.reader_scopes : can(regex("^/subscriptions/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(/resourceGroups/[^/]+)?$", s))])
    error_message = "reader_scopes must hold at least one /subscriptions/<guid> or /subscriptions/<guid>/resourceGroups/<name> entry."
  }
  validation {
    condition     = length(distinct([for s in var.reader_scopes : lower(s)])) == length(var.reader_scopes)
    error_message = "reader_scopes must not repeat a scope (Azure compares them without regard to letter case)."
  }
}

variable "appliance_auth_audience" {
  type        = string
  description = "Leave unset to have this folder create the appliance's own sign-in registration (sign_in.tf), so one destroy removes it too. Set it to use a registration the owner made (README, \"Signing in with Microsoft Entra\"): its Application ID URI, optionally followed by a space and its client id (CC_ENTRA_AUDIENCE, ADR 0004). It is never the Azure MCP registration."
  default     = null
  validation {
    condition     = var.appliance_auth_audience == null || can(regex("^[^\\s,]+( [^\\s,]+)?$", var.appliance_auth_audience))
    error_message = "appliance_auth_audience must be one or two values separated by one space, for example \"api://00000000-0000-0000-0000-000000000003\"."
  }
}

variable "sign_in_user_object_ids" {
  type        = list(string)
  description = "Entra object ids of the people (or groups) who may sign in to the appliance. Used only when this folder creates the sign-in registration. Nobody else in the directory can get a token for it."
  default     = []
  validation {
    condition     = alltrue([for id in var.sign_in_user_object_ids : can(regex("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", id))])
    error_message = "sign_in_user_object_ids must hold lower-case GUIDs."
  }
}

variable "location" {
  type        = string
  description = "The Azure region for every resource, for example the region the owner's other resources use. No default."
  validation {
    condition     = can(regex("^[a-z0-9]{3,40}$", var.location))
    error_message = "location must be an Azure region name in lower case with no spaces, such as the short form shown by `az account list-locations`."
  }
}

variable "location_short" {
  type        = string
  description = "A short code for the region, used in resource names (for example the three letters the owner's naming convention uses for that region). No default."
  validation {
    condition     = can(regex("^[a-z0-9]{2,6}$", var.location_short))
    error_message = "location_short must be 2 to 6 lower-case letters or digits."
  }
}

variable "environment" {
  type        = string
  description = "The environment word used in resource names and tags."
  default     = "prod"
  validation {
    condition     = contains(["prod", "dev", "test", "stage", "dr", "sbx"], var.environment)
    error_message = "environment must be one of the naming convention's words: prod, dev, test, stage, dr or sbx."
  }
}

variable "entra_authority_host" {
  type        = string
  description = "The Microsoft sign-in host name only, no scheme, path or port. Sovereign clouds use their own host."
  default     = "login.microsoftonline.com"
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", var.entra_authority_host))
    error_message = "entra_authority_host must be a lower-case host name only (no scheme, path or port)."
  }
}

variable "azure_mcp_telemetry_enabled" {
  type        = bool
  description = "Azure MCP Server sends usage telemetry to Microsoft by default. true (the default, the owner's decision of 2026-12-18) leaves that as it is; false sets AZURE_MCP_COLLECT_TELEMETRY=false on the Azure MCP container, which turns all of its telemetry off."
  default     = true
}

variable "azure_mcp_disable_https_redirection" {
  type        = bool
  description = "Leave false. Azure MCP Server redirects plain HTTP to HTTPS when it knows an HTTPS port; behind Container Apps it listens on plain HTTP only (the platform ends TLS in front of it), so no redirect is expected. If the first deployment shows the Azure MCP app answering 307 redirects to its own callers or probes, true sets AZURE_MCP_DANGEROUSLY_DISABLE_HTTPS_REDIRECTION=true, the setting Microsoft's own Container Apps sample uses for the same reason. Record that change as an amendment to ADR 0008."
  default     = false
}

variable "appliance_allowed_ip_ranges" {
  type        = list(string)
  description = "Public IPv4 addresses that may reach the appliance from outside its environment, as CIDR ranges: \"203.0.113.7/32\" is one address. Empty (the default) keeps it internal. Callers still have to sign in (ADR 0009). The Azure MCP app has no such setting; it is always internal."
  default     = []
  validation {
    condition     = alltrue([for r in var.appliance_allowed_ip_ranges : can(cidrnetmask(r)) && try(tonumber(split("/", r)[1]) >= 24, false)])
    error_message = "appliance_allowed_ip_ranges must hold IPv4 ranges from /24 to /32, for example \"203.0.113.7/32\". Wider ranges are refused, so it is not opened to everyone by mistake."
  }
  validation {
    condition     = length(var.appliance_allowed_ip_ranges) <= 10
    error_message = "appliance_allowed_ip_ranges takes at most 10 ranges."
  }
  validation {
    condition     = length(distinct(var.appliance_allowed_ip_ranges)) == length(var.appliance_allowed_ip_ranges)
    error_message = "appliance_allowed_ip_ranges must not repeat a range."
  }
}

variable "keep_records" {
  type        = bool
  description = "true keeps the appliance's records (decisions, answers, findings, redacted evidence) in a storage account, so a restart or an update does not lose them. false (the default) keeps them in memory only. Going back from true to false deletes the storage account and the records in it, and so does changing environment, location, location_short or tenant_id, because the account is named after them. Save your decisions to files on the web page first."
  default     = false
}

variable "read_every_hours" {
  type        = number
  description = "Read the subscriptions in reader_scopes every this many hours and check every accepted decision, without anyone asking. 0 (the default) is off; 168 is a week. What was read counts for 24 hours, so with that or more in between, verdicts are \"unknown\" until the next read."
  default     = 0
  validation {
    condition     = var.read_every_hours >= 0 && var.read_every_hours <= 168 && floor(var.read_every_hours) == var.read_every_hours
    error_message = "read_every_hours must be a whole number from 0 (off) to 168."
  }
}

variable "tags" {
  type        = map(string)
  description = "Extra tags for every resource that takes tags; a tag named here replaces the default of the same name (main.tf, local.tags)."
  default     = {}
}
