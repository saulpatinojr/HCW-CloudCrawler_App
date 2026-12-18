"""The Azure MCP Server contract the host depends on (ADR 0001): the pinned version, the namespaces, the read-only
tool allow-list, the stdio start command the contract test and the development host share, and the arguments a
hosted server is started with over HTTP (ADR 0008), which the HTTP contract test starts the pinned package with."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping

from mcp.client.stdio import StdioServerParameters

PIN = "3.0.0"
# Exactly the pinned version, optionally followed by `+` and build metadata, which is how the real server names its
# build (`3.0.0+6369a8a7...`). `3.0.01`, `3.0.0-beta` and `30.0.0` are other versions.
_PINNED = re.compile(r"3\.0\.0(\+[0-9A-Za-z.-]{1,128})?")


def is_pinned_version(version: object) -> bool:
    """True when `version` is what Azure MCP Server 3.0.0 reports. Every host asks this one function."""
    return isinstance(version, str) and _PINNED.fullmatch(version) is not None


NAMESPACES = ("advisor", "pricing", "policy", "group", "subscription", "wellarchitectedframework", "cloudarchitect")

# Every tool the appliance may call. All are read-only, non-destructive and need no elicitation (the contract test
# proves it against the pinned snapshot). A name outside this set is refused by the host before any request.
ALLOWED_TOOLS = frozenset(
    {
        "subscription_list",
        "group_list",
        "group_resource_list",
        "advisor_recommendation_list",
        "advisor_recommendation_summary",
        "advisor_metadata_list",
        "advisor_metadata_get",
        "advisor_remediation_get",
        "policy_assignment_list",
        "pricing_get",
        "wellarchitectedframework_serviceguide_get",
        "cloudarchitect_design",
    }
)


def server_params(env: Mapping[str, str] | None = None, *, npx: str | None = None) -> StdioServerParameters:
    """`npx @azure/mcp@3.0.0 server start --read-only --mode all --namespace ... --structured-output-mode compact`.

    `AZURE_*` variables are not passed through, so the child never sees a secret-bearing variable even if one were
    present; `AZURE_TOKEN_CREDENTIALS` is set by the caller (the contract test pins a credential class that never
    prompts and is never exercised; the development host leaves the developer's own chain)."""
    env = dict(os.environ if env is None else env)
    command = npx or shutil.which("npx", path=env.get("PATH"))
    if command is None:
        raise FileNotFoundError("npx is not on PATH; Node.js 26 (22 or later) is needed to start Azure MCP Server")
    args = [
        "-y",
        f"@azure/mcp@{PIN}",
        "server",
        "start",
        "--read-only",
        "--mode",
        "all",
        "--structured-output-mode",
        "compact",
    ]
    for namespace in NAMESPACES:
        args += ["--namespace", namespace]
    child_env = {k: v for k, v in env.items() if not k.startswith("AZURE_") or k == "AZURE_TOKEN_CREDENTIALS"}
    return StdioServerParameters(command=command, args=args, env=child_env)


# Switches a hosted server is never started with (ADR 0008, decision 1.4). The HTTP contract test adds the first one
# for a server on this computer's own address only, because no Entra directory exists there to issue a token.
NEVER_PASSED_WHEN_HOSTED = (
    "--dangerously-disable-http-incoming-auth",
    "--dangerously-disable-elicitation",
    "--dangerously-disable-ssrf-protections-by-namespace",
)


def http_server_args() -> list[str]:
    """What follows `server start` for a hosted Azure MCP Server 3.0.0 (ADR 0008, decision 1.4), in that order:
    streamable HTTP, the hosting environment's own identity for calls to Azure, read-only, every tool listed on its
    own, compact structured output, no proxied tools, and the namespaces above. Written once, here."""
    args = [
        "--transport",
        "http",
        "--outgoing-auth-strategy",
        "UseHostingEnvironmentIdentity",
        "--read-only",
        "--mode",
        "all",
        "--structured-output-mode",
        "compact",
        "--disable-proxy-tools",
    ]
    for namespace in NAMESPACES:
        args += ["--namespace", namespace]
    return args
