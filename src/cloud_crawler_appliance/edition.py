"""The App edition's startup guard.

What it refuses is what it will always refuse: a secret-bearing credential variable in the environment. The Azure MCP
host, when configured, reaches Azure MCP Server in one of three ways. `stdio` (the development model) runs it as a child
process that authenticates with the developer's own credential chain; `recorded` replays recordings; in both the
appliance holds no token at all. `http` (ADR 0008) calls a hosted Azure MCP Server, and there the appliance does hold
one token, in memory only: a token for the Azure MCP application, asked from the container's own managed identity, which
that server alone accepts. It is not a token for Azure Resource Manager, and the token is never written to a log, a
file, the ledger or a response. The appliance's identity has no Azure role, or one when the records are kept in Azure
Storage: reading and writing the one container they are in (records.py). A managed identity needs none of the refused
variables (Azure hands the container `IDENTITY_ENDPOINT` and `IDENTITY_HEADER`), so the list below does not change. A
delegated token forwarded per request (on-behalf-of) is a later decision (ADR 0008, decision 2.7). The lab edition's
stricter guard (no cloud SDK importable, refusal under an identity endpoint) lives in HCW-CloudCrawler_AddOn.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

EDITION = "appliance"
AZURE_CONNECTIVITY = "not-configured"  # the default; `azure_connectivity` names the configured host mode
CONNECTIVITY_BY_MODE = {
    "off": AZURE_CONNECTIVITY,
    "stdio": "stdio-developer-credential",
    "recorded": "recorded",
    "http": "http-managed-identity",
}
# `http` with CC_AZMCP_AUTH=none: a test server on this computer's own address, no identity. Never a hosted run.
HTTP_LOCAL_TEST_CONNECTIVITY = "http-local-test-no-identity"
CAPABILITIES = ("evidence", "decisions", "drift", "proposals", "reviews", "mcp")
FORBIDDEN_ENV = (
    "AZURE_CLIENT_SECRET",
    "AZURE_CLIENT_CERTIFICATE_PATH",
    "AZURE_CLIENT_CERTIFICATE_PASSWORD",
    "AZURE_USERNAME",
    "AZURE_PASSWORD",
)


class EditionError(RuntimeError):
    """Raised when the appliance must not start. The message names a variable, never its value."""


def refuse_forbidden_env(env: Mapping[str, str] | None = None) -> None:
    env = os.environ if env is None else env
    present = [name for name in FORBIDDEN_ENV if env.get(name, "") != ""]
    if present:
        raise EditionError("secret-bearing credential variable present: " + ", ".join(present))


def azure_connectivity(mode: str, auth: str = "") -> str:
    """What `/api/health` reports: never a credential, only how the host reaches Azure MCP. It states what is
    configured; it is not a live check, and the health route calls nothing."""
    if mode == "http" and auth == "none":
        return HTTP_LOCAL_TEST_CONNECTIVITY
    return CONNECTIVITY_BY_MODE.get(mode, AZURE_CONNECTIVITY)


def assert_appliance_ready(env: Mapping[str, str] | None = None) -> None:
    refuse_forbidden_env(env)
