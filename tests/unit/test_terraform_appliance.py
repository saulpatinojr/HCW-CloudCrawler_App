"""The deployment code under infrastructure/terraform/appliance-azure, pinned as tests (ADR 0008, decision 6).

`terraform fmt`, `validate` and `test` run in the `terraform` job of ci.yml, with mocked providers and no sign-in. The
checks here need no Terraform: they hold the files to the rest of the repository. The arguments of the Azure MCP
container must be the list written once in mcp_host/contract.py; the settings handed to the appliance must be names
config.py reads; and nothing in the folder may create, read or store a secret. These are static checks of the text.
Nothing here plans or applies anything. cleanup.ps1 is run in test_cleanup_script.py, against stand-ins."""

from __future__ import annotations

import json
import re
from pathlib import Path

from cloud_crawler_appliance.mcp_host.contract import NAMESPACES, NEVER_PASSED_WHEN_HOSTED, http_server_args

ROOT = Path(__file__).resolve().parents[2]
TF = ROOT / "infrastructure" / "terraform" / "appliance-azure"
FILES = sorted(TF.glob("*.tf"))


def code(path: Path) -> str:
    """The file without its comment lines, so a comment can never satisfy or break an assertion."""
    return "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")
    )


ALL = "\n".join(code(path) for path in FILES)
MAIN = code(TF / "main.tf")


def block(text: str, opening: str) -> str:
    """The text of the block that starts with `opening`, up to the `}` that closes it (by indentation)."""
    start = text.index(opening)
    indent = len(opening) - len(opening.lstrip())
    lines = text[start:].split("\n")
    for number, line in enumerate(lines[1:], start=1):
        if line.startswith(" " * indent + "}") and len(line) - len(line.lstrip()) == indent:
            return "\n".join(lines[: number + 1])
    raise AssertionError(f"the block {opening!r} never closes")


def has_default(variable: str) -> bool:
    """True when the variable's block has a `default = ...` line (a description may say the word)."""
    return re.search(r"(?m)^\s*default\s*=", variable) is not None


def test_the_folder_holds_the_expected_files():
    assert [p.name for p in FILES] == ["auth.tf", "main.tf", "outputs.tf", "records.tf", "sign_in.tf", "variables.tf"]
    for name in (
        "azure-mcp-args.json",
        "cleanup.ps1",
        "terraform.tfvars.example",
        ".terraform.lock.hcl",
        "tests/hosted_run.tftest.hcl",
    ):
        assert (TF / name).is_file(), name


def test_the_azure_mcp_arguments_are_the_ones_the_contract_lists_in_that_order():
    args = json.loads((TF / "azure-mcp-args.json").read_text(encoding="utf-8"))
    assert args == http_server_args(), (
        "azure-mcp-args.json must equal http_server_args() in mcp_host/contract.py; change contract.py first, then "
        "copy the list here"
    )
    assert not set(args) & set(NEVER_PASSED_WHEN_HOSTED) and not any(a.startswith("--dangerously") for a in args)
    assert [args[n + 1] for n, a in enumerate(args) if a == "--namespace"] == list(NAMESPACES)
    assert 'azure_mcp_args = jsondecode(file("${path.module}/azure-mcp-args.json"))' in MAIN
    container = block(MAIN, '    container {\n      name   = "azure-mcp"')
    assert "args   = local.azure_mcp_args" in container, "the flags reach the container as arguments"
    assert not re.search(r"(?m)^\s*command\s*=", ALL), "the image's own start command is kept (ADR 0008, decision 1.3)"


def test_only_the_appliance_can_be_opened_one_replica_each_with_http_probes():
    for app, path in (("azure_mcp", "/health"), ("appliance", "/api/health")):
        body = block(MAIN, f'resource "azurerm_container_app" "{app}" {{')
        assert "allow_insecure_connections = false" in body and "target_port                = 8080" in body
        assert "min_replicas = 1" in body and "max_replicas = 1" in body, app
        for probe in ("startup_probe", "liveness_probe", "readiness_probe"):
            text = block(body, f"      {probe} {{")
            assert (
                f'path                    = "{path}"' in text
                or f'path             = "{path}"' in text
                or (f'path      = "{path}"' in text)
            ), f"{app}: {probe} must ask {path}"
            assert "transport" in text and '"HTTP"' in text and "8080" in text
    azure_mcp = block(MAIN, 'resource "azurerm_container_app" "azure_mcp" {')
    assert "external_enabled           = false" in azure_mcp, "the Azure MCP app has no switch: it is always internal"
    appliance = block(MAIN, 'resource "azurerm_container_app" "appliance" {')
    assert "external_enabled           = local.appliance_external\n" in appliance
    assert "appliance_external = length(var.appliance_allowed_ip_ranges) > 0" in MAIN, "open only to listed addresses"
    assert 'action           = "Allow"' in appliance and '"Deny"' not in appliance
    assert "ip_security_restriction" not in azure_mcp
    variable = block(code(TF / "variables.tf"), 'variable "appliance_allowed_ip_ranges" {')
    assert "default     = []" in variable and ">= 24" in variable, "closed by default, and never open to a wide range"


def test_each_app_has_its_own_identity_and_reader_goes_to_the_azure_mcp_identity_only():
    azure_mcp = block(MAIN, 'resource "azurerm_container_app" "azure_mcp" {')
    appliance = block(MAIN, 'resource "azurerm_container_app" "appliance" {')
    assert "identity_ids = [azurerm_user_assigned_identity.azure_mcp.id]" in azure_mcp
    assert "identity_ids = [azurerm_user_assigned_identity.appliance.id]" in appliance
    assert "azurerm_user_assigned_identity.appliance" not in azure_mcp, (
        "the Azure MCP app never holds the other identity"
    )
    assert "azurerm_user_assigned_identity.azure_mcp.id" not in appliance, "the appliance cannot read Azure itself"
    assert ALL.count('resource "azurerm_role_assignment"') == 2, "Reader, and the appliance's own records"
    reader = block(MAIN, 'resource "azurerm_role_assignment" "reader" {')
    assert 'role_definition_name = "Reader"' in reader
    assert "principal_id         = azurerm_user_assigned_identity.azure_mcp.principal_id" in reader
    assert set(re.findall(r'role_definition_name\s*=\s*"([^"]+)"', ALL)) == {
        "Reader",
        "Storage Blob Data Contributor",
    }
    records = block(ALL, 'resource "azurerm_role_assignment" "records" {')
    assert "count                = var.keep_records ? 1 : 0" in records
    assert 'role_definition_name = "Storage Blob Data Contributor"' in records
    assert "scope                = azurerm_storage_container.records[0].id" in records, "one container, not the account"
    assert "principal_id         = azurerm_user_assigned_identity.appliance.principal_id" in records
    for broader in ('"Contributor"', "Owner", "role_definition_id", "Cost Management Reader", "Data Reader"):
        assert broader not in ALL, broader


def test_the_appliance_receives_only_settings_that_config_reads_and_no_azure_variable():
    settings = MAIN[MAIN.index("  appliance_env = merge(") : MAIN.index("  azure_mcp_env = merge(")]
    names = re.findall(r"(?m)^\s+([A-Z][A-Z0-9_]*)\s+=", settings)
    assert names == [
        "PORT",
        "CC_AUTH_MODE",
        "CC_ENTRA_TENANT_ID",
        "CC_ENTRA_AUDIENCE",
        "CC_ALLOWED_HOSTS",
        "CC_AZMCP_MODE",
        "CC_AZMCP_URL",
        "CC_AZMCP_AUTH",
        "CC_AZMCP_AUDIENCE",
        "CC_AZMCP_IDENTITY_CLIENT_ID",
        "CC_WEB_CLIENT_ID",
        "CC_WEB_SUBSCRIPTION_IDS",
        "CC_PARTLY_READ_SUBSCRIPTION_IDS",
        "CC_READ_EVERY_HOURS",
        "CC_RECORDS_BLOB_URL",
        "CC_RECORDS_IDENTITY_CLIENT_ID",
    ]
    assert not [n for n in names if n.startswith("AZURE_")], "the appliance is given no AZURE_* variable (decision 2.5)"
    config = (ROOT / "src" / "cloud_crawler_appliance" / "config.py").read_text(encoding="utf-8")
    main = (ROOT / "src" / "cloud_crawler_appliance" / "__main__.py").read_text(encoding="utf-8")
    for name in names:
        assert f'"{name}"' in config + main, f"{name} is not a setting the appliance reads"
    assert (
        'CC_AZMCP_MODE               = "http"' in settings
        and 'CC_AZMCP_AUTH               = "managed-identity"' in settings
    )
    assert 'CC_AUTH_MODE                = "entra"' in settings, "the image listens on every address (ADR 0004)"
    assert 'CC_AZMCP_URL                = "https://' in settings, "the appliance refuses a plain http:// address"
    for refused in ("CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK", "AZURE_CLIENT_SECRET", "AZURE_CLIENT_CERTIFICATE"):
        assert refused not in ALL, refused


def test_the_azure_mcp_container_receives_identifiers_and_switches_only():
    settings = block(MAIN, "  azure_mcp_env = merge(")
    for name in (
        "ASPNETCORE_URLS",
        "AZURE_CLIENT_ID",
        "AZURE_TOKEN_CREDENTIALS",
        "AzureAd__Instance",
        "AzureAd__TenantId",
        "AzureAd__ClientId",
    ):
        assert re.search(rf"(?m)^\s+{name}\s+=", settings), name
    assert 'AZURE_TOKEN_CREDENTIALS = "managedidentitycredential"' in settings
    assert 'var.azure_mcp_telemetry_enabled ? {} : { AZURE_MCP_COLLECT_TELEMETRY = "false" }' in settings
    telemetry = block(code(TF / "variables.tf"), 'variable "azure_mcp_telemetry_enabled" {')
    assert "default     = true" in telemetry, (
        "telemetry stays on unless the owner turns it off (decision of 2026-12-18)"
    )
    assert "AZURE_MCP_INCLUDE_PRODUCTION_CREDENTIALS" not in ALL, "removed upstream; this design does not set it"
    assert "disable-http-incoming-auth" not in ALL.lower() and "DISABLE_HTTP_INCOMING_AUTH" not in ALL


def test_nothing_creates_reads_or_stores_a_secret():
    for forbidden in (
        "azuread_application_password",
        "azuread_application_certificate",
        "azuread_service_principal_password",
        "azuread_service_principal_certificate",
        "azuread_application_federated_identity_credential",
        "azurerm_key_vault",
        "client_secret",
        "secret_name",
        "sensitive",
        "registry {",
        "random_password",
        "connection_string",
    ):
        assert forbidden not in ALL, f"{forbidden}: no secret in state (ADR 0008, decision 6.4)"
    assert not re.search(r"(?m)^\s*secret\s*\{", ALL), "no `secret` block on either container app"
    assert not re.search(r"(?m)^\s*\w*password\w*\s*(=|\{)", ALL), "no password argument or block anywhere"
    assert not re.search(r"(?m)^\s*backend\s+\"", ALL), (
        "no backend is configured here; the owner chooses where state lives"
    )
    registration = block(code(TF / "auth.tf"), 'resource "azuread_application" "azure_mcp" {')
    assert "value                = local.azure_mcp_role_value" in registration
    assert (
        'allowed_member_types = ["Application"]' in registration
        and 'sign_in_audience        = "AzureADMyOrg"' in registration
    )
    assert 'azure_mcp_role_value = "Mcp.Tools.ReadWrite.All"' in code(TF / "auth.tf")
    assignment = block(code(TF / "auth.tf"), 'resource "azuread_app_role_assignment" "appliance" {')
    assert "principal_object_id = azurerm_user_assigned_identity.appliance.principal_id" in assignment
    assert code(TF / "auth.tf").count('resource "azuread_app_role_assignment"') == 1, (
        "the appliance's identity is the only assignee of the Azure MCP role"
    )
    sign_in = code(TF / "sign_in.tf")
    assert "azure_mcp" not in sign_in, "signing in to the appliance never reaches the Azure MCP registration"
    assert "app_role_assignment_required = true" in sign_in, "only the listed people get a token"


def test_the_records_have_no_key_no_shared_link_and_are_off_by_default():
    account = block(ALL, 'resource "azurerm_storage_account" "records" {')
    for line in (
        "count                    = var.keep_records ? 1 : 0",
        "shared_access_key_enabled        = false",
        "allow_nested_items_to_be_public  = false",
        'min_tls_version                  = "TLS1_2"',
        "versioning_enabled = true",
    ):
        assert line in account, line
    assert 'container_access_type = "private"' in ALL and "storage_use_azuread = true" in MAIN
    for forbidden in ("_access_key ", "primary_", "sas_", "_sas"):
        assert forbidden not in ALL, f"{forbidden}: the records are reached with the managed identity only"
    variables = code(TF / "variables.tf")
    assert "default     = false" in block(variables, 'variable "keep_records" {')
    assert "default     = 0" in block(variables, 'variable "read_every_hours" {')
    assert "depends_on = [azurerm_role_assignment.records]" in block(
        MAIN, 'resource "azurerm_container_app" "appliance" {'
    ), "the role is there before the app that needs it"


def test_the_cleanup_removes_only_what_the_state_records_and_checks_it_is_gone():
    script = (TF / "cleanup.ps1").read_text(encoding="utf-8")
    assert "terraform show -json" in script and "terraform plan -destroy" in script
    for by_name in ("az group delete", "az ad app delete", "az resource delete", "-auto-approve"):
        assert by_name not in script, f"{by_name}: nothing is removed by name or without the plan"
    assert script.index("if ($Preview)") < script.index("terraform apply"), "a preview ends before anything changes"
    assert script.index("Read-Host") < script.index("terraform apply"), "it asks first"
    assert "az group exists" in script and "az role assignment list" in script and "deletedItems" in script


def test_a_service_principal_is_removed_before_the_uri_of_its_registration():
    """Side by side, Entra answers 400 "identifierUris changed concurrently" and the clean-up stops (2026-12-27)."""
    uris = re.findall(r'resource "azuread_application_identifier_uri" "(\w+)"', ALL)
    assert sorted(uris) == ["azure_mcp", "sign_in"]
    for name in uris:
        principal = block(ALL, f'resource "azuread_service_principal" "{name}"')
        assert f"depends_on = [azuread_application_identifier_uri.{name}]" in principal


def test_images_are_deployed_by_digest_and_never_by_a_floating_tag():
    variables = code(TF / "variables.tf")
    image = block(variables, 'variable "image_ref" {')
    assert not has_default(image), "image_ref has no default"
    assert 'regex("^docker\\\\.io/hybridcloudworks/img-cc-appliance-app@sha256:[0-9a-f]{64}$", var.image_ref)' in image
    azure_mcp = block(variables, 'variable "azure_mcp_image_ref" {')
    assert "@sha256:[0-9a-f]{64}$" in azure_mcp
    assert not re.search(r":latest\b", ALL.replace("for example :latest", "")), "no floating tag"
    assert "image  = var.image_ref" in MAIN and "image  = var.azure_mcp_image_ref" in MAIN


def test_no_real_tenant_subscription_or_region_is_named():
    variables = code(TF / "variables.tf")
    for name in ("tenant_id", "reader_scopes", "location", "location_short", "image_ref"):
        assert not has_default(block(variables, f'variable "{name}" {{')), f"{name} must have no default"
    everything = ALL + (TF / "terraform.tfvars.example").read_text(encoding="utf-8")
    everything += (TF / "tests" / "hosted_run.tftest.hcl").read_text(encoding="utf-8")
    guids = set(re.findall(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", everything))
    assert guids and all(re.fullmatch(r"00000000-0000-0000-0000-0000000000\d\d", g) for g in guids), guids
    assert "subscription_id" not in ALL, "the subscription comes from ARM_SUBSCRIPTION_ID, never from a file"


def test_the_providers_are_pinned_and_locked():
    assert 'azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }' in MAIN
    assert 'azuread = { source = "hashicorp/azuread", version = "~> 3.0" }' in MAIN
    lock = (TF / ".terraform.lock.hcl").read_text(encoding="utf-8")
    for provider in ("registry.terraform.io/hashicorp/azurerm", "registry.terraform.io/hashicorp/azuread"):
        assert f'provider "{provider}"' in lock
    assert set(re.findall(r'provider "([^"]+)"', lock)) == {
        "registry.terraform.io/hashicorp/azurerm",
        "registry.terraform.io/hashicorp/azuread",
    }, "no third provider"


def test_ci_formats_validates_and_tests_the_folder_without_any_sign_in():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = ci.split("\n  terraform:\n", 1)[1].split("\n  image:\n", 1)[0]
    for needle in (
        "hashicorp/setup-terraform@",
        "terraform fmt -check -recursive infrastructure/terraform",
        "terraform -chdir=infrastructure/terraform/appliance-azure init -backend=false -input=false -lockfile=readonly",
        "terraform -chdir=infrastructure/terraform/appliance-azure validate",
        "terraform -chdir=infrastructure/terraform/appliance-azure test",
    ):
        assert needle in job, needle
    for forbidden in ("azure/login", "ARM_", "id-token", "secrets."):
        assert forbidden not in job, f"{forbidden}: the job validates and tests only"
    # `terraform apply`, and the same with options between the two words (`terraform -chdir=... apply`).
    changes_something = re.compile(r"\bterraform\b[^\n#]*\s(apply|destroy|import)\b")
    plans = re.compile(r"\bterraform\b[^\n#]*\splan\b")
    code_lines = [line for line in job.splitlines() if not line.lstrip().startswith("#")]
    assert not any(changes_something.search(line) or plans.search(line) for line in code_lines), (
        "the job formats, validates and tests; it never plans against Azure, applies or destroys"
    )
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.lstrip().startswith("#"):
                assert not changes_something.search(line), f"{path.name}: no workflow applies or destroys"
