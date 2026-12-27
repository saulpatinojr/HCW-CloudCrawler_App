"""The Azure MCP Server 3.0.0 contract over HTTP (ADR 0008, decision 3.7): the same tools as over stdio.

Starts the same pinned package, `npx @azure/mcp@3.0.0`, with `--transport http` and the arguments a hosted server is
started with (`mcp_host.contract.http_server_args`), listening on this computer's own address (`127.0.0.1`) only. The
appliance's own HTTP host then opens it and lists its tools, and the list is compared with the SAME committed snapshot
the stdio test uses. Only `initialize` and `tools/list` are sent: no Azure sign-in, no Azure call. This test never
writes the snapshot; regenerating it stays the stdio test's job (CC_UPDATE_SNAPSHOT=1, locally only).

The first test switches the server's incoming sign-in off, which a hosted server never does: on this computer there is
no Entra directory to issue a token, and the server is reachable from this computer only. The second test leaves
sign-in on, with made-up directory values, and proves the server then refuses a caller that has no token.

Each test stops the server it started (the whole process group), and fails if it is still running afterwards.

Marked `azmcp`: excluded from the default run (pyproject addopts), run by `make test-contract` and the CI job.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx2
import mcp_types
import pytest
from test_azmcp_tools_list import SNAPSHOT, _snapshot_of

from cloud_crawler_appliance.mcp_host import HostError, HttpAzureMcpHost
from cloud_crawler_appliance.mcp_host.contract import (
    ALLOWED_TOOLS,
    NEVER_PASSED_WHEN_HOSTED,
    PIN,
    http_server_args,
    is_pinned_version,
)
from cloud_crawler_appliance.security import logging as logs

pytestmark = pytest.mark.azmcp

START_TIMEOUT_SECONDS = 240  # the first run downloads the package


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def azure_mcp_over_http(tmp_path: Path, *, incoming_sign_in: bool) -> Iterator[str]:
    """Start the pinned server on a free loopback port, yield its address, and always stop it again."""
    npx = shutil.which("npx")
    if npx is None:
        pytest.skip("npx is not on PATH; Node.js 26 (22 or later) is needed for the contract test")
    port = _free_port()
    home = Path(os.environ.get("HOME", str(tmp_path)))
    env = {k: v for k, v in os.environ.items() if not k.startswith("AZURE_")}
    env.update(
        {
            "ASPNETCORE_URLS": f"http://127.0.0.1:{port}",  # this computer's own address only
            # A credential class that never prompts and is never exercised: no tool is called.
            "AZURE_TOKEN_CREDENTIALS": "ManagedIdentityCredential",
            "AZURE_MCP_COLLECT_TELEMETRY": "false",
            # With sign-in on, the server writes key files under the home folder: give it a throwaway one, and keep
            # npm's download cache where it is so the package is not fetched again.
            "HOME": str(tmp_path),
            "NPM_CONFIG_CACHE": os.environ.get("NPM_CONFIG_CACHE", str(home / ".npm")),
        }
    )
    args = [npx, "-y", f"@azure/mcp@{PIN}", "server", "start", *http_server_args()]
    if incoming_sign_in:
        env.update(
            {
                "AzureAd__Instance": "https://login.microsoftonline.com/",
                "AzureAd__TenantId": "00000000-0000-0000-0000-000000000001",
                "AzureAd__ClientId": "00000000-0000-0000-0000-000000000002",
            }
        )
    else:
        args.append(NEVER_PASSED_WHEN_HOSTED[0])
    log = (tmp_path / "server.log").open("wb")
    process = subprocess.Popen(  # noqa: S603 # nosec B603 - fixed argument list, no shell
        args, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
    )
    try:
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while True:
            if process.poll() is not None:
                pytest.fail(f"Azure MCP Server exited with code {process.returncode} before it listened")
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                if time.monotonic() > deadline:
                    pytest.fail("Azure MCP Server did not listen in time")
                time.sleep(0.25)
        yield f"http://127.0.0.1:{port}"
    finally:
        _stop(process)
        log.close()


def _stop(process: subprocess.Popen) -> None:
    """Stop npx and the server it started (one process group): ask first, then insist. Fail if anything survives."""
    if os.name == "nt":  # no process groups to signal: Windows ends the tree by its root's id, and waits for it
        taskkill = Path(os.environ["SYSTEMROOT"]) / "System32" / "taskkill.exe"
        subprocess.run([taskkill, "/PID", str(process.pid), "/T", "/F"], check=True, capture_output=True)  # noqa: S603 # nosec B603
        process.wait(timeout=15)
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            continue
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                os.killpg(process.pid, 0)  # raises once no process of the group is left
            except ProcessLookupError:
                return
            time.sleep(0.1)
    with pytest.raises(ProcessLookupError):
        os.killpg(process.pid, 0)


def test_tools_list_over_http_matches_the_same_pinned_snapshot(tmp_path):
    logs.configure(silent=True)

    async def run(address: str):
        host = HttpAzureMcpHost(f"{address}/", auth="none", connect_timeout_seconds=5, read_timeout_seconds=60)
        async with host:  # `initialize`: the host itself refuses a server that is not the pinned version
            version = host._server_version
            return version, await host.list_tools()  # `tools/list`

    try:
        with azure_mcp_over_http(tmp_path, incoming_sign_in=False) as address:
            version, listed = asyncio.run(run(address))
    finally:
        logs.configure(silent=False)
    assert is_pinned_version(version), version
    current = _snapshot_of([mcp_types.Tool.model_validate(tool) for tool in listed])
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert is_pinned_version(expected["serverVersion"])
    assert set(current) == set(expected["tools"]), sorted(set(current) ^ set(expected["tools"]))
    for name, tool in current.items():
        assert tool == expected["tools"][name], f"contract of {name} over HTTP differs from the snapshot"
    for name in sorted(ALLOWED_TOOLS):
        assert name in current, f"{name} is on the allow-list but not in the tool list over HTTP"


def test_with_sign_in_on_a_caller_without_a_token_is_refused(tmp_path):
    logs.configure(silent=True)

    async def run(address: str) -> str:
        host = HttpAzureMcpHost(f"{address}/", auth="none", connect_timeout_seconds=5, read_timeout_seconds=60)
        with pytest.raises(HostError) as raised:
            async with host:
                pytest.fail("a server with sign-in on must not open for a caller that has no token")
        return raised.value.code

    try:
        with azure_mcp_over_http(tmp_path, incoming_sign_in=True) as address:
            code = asyncio.run(run(address))
            health = httpx2.get(f"{address}/health", trust_env=False, timeout=30)
            refused = httpx2.post(
                f"{address}/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, trust_env=False, timeout=30
            )
    finally:
        logs.configure(silent=False)
    assert code == "server_auth"
    assert health.status_code == 200  # the health route the deployment will probe answers without a token
    assert refused.status_code == 401 and refused.headers.get("www-authenticate", "").startswith("Bearer")
