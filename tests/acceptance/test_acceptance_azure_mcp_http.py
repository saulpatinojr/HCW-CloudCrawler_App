"""Acceptance: the hosted Azure MCP connection end to end on this computer's own address (ADR 0008, decision 3).

The whole appliance runs with `CC_AZMCP_MODE=http` and talks over real loopback sockets to a fake Azure MCP Server
and a fake managed identity endpoint (`hosted_fakes.loopback_app`). No Azure, no real identity, no real token.

What it proves: a run asks the identity endpoint for a token, sends it to the server, and ingests every result as an
observation made under a managed identity; and when the server is not there, the appliance says so with a fixed code
and writes nothing.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys

from fastapi.testclient import TestClient
from hosted_fakes import (
    FAKE_AUDIENCE,
    FAKE_IDENTITY_CLIENT_ID,
    FAKE_IDENTITY_HEADER,
    FAKE_TOKEN,
    FakeAzureMcp,
    FakeIdentityEndpoint,
    loopback_app,
)
from mcp.client import Client

from cloud_crawler_appliance.api import create_app
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.security import logging as logs

SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ACTOR = "00000000-0000-0000-0000-000000000011"


def closed_port() -> int:
    """A loopback port nothing listens on: bound once to find a free number, then released."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def hosted_env(quiet_env: dict, base: str) -> dict[str, str]:
    return {
        **quiet_env,
        "CC_AZMCP_MODE": "http",
        "CC_AZMCP_URL": f"{base}/",
        "CC_AZMCP_AUDIENCE": FAKE_AUDIENCE,
        "CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID,
        "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "2",
        "CC_AZMCP_READ_TIMEOUT_SECONDS": "10",
        "IDENTITY_ENDPOINT": f"{base}/msi/token",
        "IDENTITY_HEADER": FAKE_IDENTITY_HEADER,
    }


def health_of(base: str) -> dict:
    import httpx2

    return httpx2.get(f"{base}/api/health", trust_env=False).json()


def test_a_hosted_run_collects_under_a_managed_identity(serve_app, quiet_env, observations_decision):
    azmcp, identity = FakeAzureMcp(accept={FAKE_TOKEN}), FakeIdentityEndpoint()
    far = serve_app(loopback_app(azmcp, identity))
    env = hosted_env(quiet_env, far)
    appliance = serve_app(create_app(Settings.from_env(env), env=env))

    health = health_of(appliance)
    assert health["azureConnectivity"] == "http-managed-identity"
    assert (health["id"], health["edition"], health["production"]) == ("cloud-crawler", "appliance", False)
    assert "version" in health and health["ledger"]["evidence"] == 0
    # health states what is configured and calls nothing: neither fake has been asked anything yet
    assert azmcp.requests == [] and identity.requests == []

    async def run():
        async with Client(f"{appliance}/mcp") as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools["collection_run_azure"].meta["callsAzure"] is True
            assert all(t.meta["callsAzure"] is False for name, t in tools.items() if name != "collection_run_azure")
            created = await client.call_tool("adr_create", {"decision": observations_decision})
            collected = await client.call_tool(
                "collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR}
            )
            assert collected.is_error is False, collected.content
            listed = await client.call_tool("evidence_list", {"kind": "azure-mcp-result"})
            evaluated = await client.call_tool(
                "drift_evaluate", {"decisionId": created.structured_content["decisionId"]}
            )
            return collected.structured_content, listed.structured_content, evaluated.structured_content

    collected, listed, evaluated = asyncio.run(run())
    run = collected["run"]
    assert run["summary"] == {"evidence": 10, "rows": 24, "errors": 0} and collected["azureConnectivity"] == "http"
    assert run["identityMode"] == "managed-identity" and run["errors"] == []
    assert listed["total"] == 10
    assert all(e["sourceType"] == "azure-mcp" and e["collectionRunId"] == run["runId"] for e in listed["evidence"])
    # the same verdicts the recorded host gives for the same made-up data: the transport changes nothing downstream
    assert evaluated["result"]["summary"] == {
        "supported": 2,
        "contradicted": 2,
        "unknown": 0,
        "notApplicable": 0,
        "score": 45.5,
        "coverage": 1.0,
    }
    # one token request with the documented shape, then the token on every request to the server
    [asked] = identity.requests
    assert asked["params"] == {
        "resource": FAKE_AUDIENCE,
        "api-version": "2019-08-01",
        "client_id": FAKE_IDENTITY_CLIENT_ID,
    }
    assert asked["headers"]["x-identity-header"] == FAKE_IDENTITY_HEADER
    # nine questions, then one for each of the two resource groups (kept as one record)
    assert azmcp.methods == ["initialize"] + ["tools/call"] * 11
    assert all(r["headers"]["authorization"] == f"Bearer {FAKE_TOKEN}" for r in azmcp.requests)
    assert health_of(appliance)["ledger"]["evidence"] == 10


def test_an_unreachable_server_is_named_and_nothing_is_written(serve_app, quiet_env):
    # Nothing listens at the server's address. The identity endpoint is there, so the failure is the server's.
    azmcp, identity = FakeAzureMcp(), FakeIdentityEndpoint()
    far = serve_app(loopback_app(azmcp, identity))
    env = {**hosted_env(quiet_env, far), "CC_AZMCP_URL": f"http://127.0.0.1:{closed_port()}/"}
    appliance = serve_app(create_app(Settings.from_env(env), env=env))
    assert health_of(appliance)["azureConnectivity"] == "http-managed-identity"  # configured, not checked

    async def run():
        async with Client(f"{appliance}/mcp") as client:
            refused = await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})
            listed = await client.call_tool("evidence_list", {})
            reviews = await client.call_tool("review_list", {})
            return refused, listed.structured_content, reviews.structured_content

    refused, listed, reviews = asyncio.run(run())
    text = "".join(getattr(item, "text", "") for item in refused.content)
    assert refused.is_error is True and refused.structured_content is None
    assert "server_unreachable: " in text and "no evidence was written" in text
    assert "127.0.0.1" not in text and FAKE_TOKEN not in text and ACTOR not in text
    assert listed["total"] == 0 and reviews["total"] == 0
    assert health_of(appliance)["ledger"] == {
        "decisions": 0,
        "evidence": 0,
        "openContradictions": 0,
        "openProposals": 0,
        "kept": "memory",
        "saveFailed": False,
        "changesOverruled": 0,
    }
    assert azmcp.requests == [] and len(identity.requests) == 1


def test_without_an_identity_nothing_is_sent_to_the_server(serve_app, quiet_env):
    azmcp, identity = FakeAzureMcp(), FakeIdentityEndpoint()
    far = serve_app(loopback_app(azmcp, identity))
    env = {k: v for k, v in hosted_env(quiet_env, far).items() if not k.startswith("IDENTITY_")}
    appliance = serve_app(create_app(Settings.from_env(env), env=env))

    async def run():
        async with Client(f"{appliance}/mcp") as client:
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    refused = asyncio.run(run())
    text = "".join(getattr(item, "text", "") for item in refused.content)
    assert refused.is_error is True and "identity_unavailable: " in text
    assert azmcp.requests == [] and identity.requests == []
    assert health_of(appliance)["ledger"]["evidence"] == 0


def test_a_local_test_server_without_sign_in_is_reported_as_exactly_that(serve_app, quiet_env):
    azmcp, identity = FakeAzureMcp(), FakeIdentityEndpoint()
    far = serve_app(loopback_app(azmcp, identity))
    env = {**quiet_env, "CC_AZMCP_MODE": "http", "CC_AZMCP_URL": f"{far}/", "CC_AZMCP_AUTH": "none"}
    appliance = serve_app(create_app(Settings.from_env(env), env=env))
    assert health_of(appliance)["azureConnectivity"] == "http-local-test-no-identity"

    async def run():
        async with Client(f"{appliance}/mcp") as client:
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    collected = asyncio.run(run())
    assert collected.is_error is False and collected.structured_content["run"]["identityMode"] == "none"
    assert identity.requests == [] and all("authorization" not in r["headers"] for r in azmcp.requests)


def test_start_up_in_the_hosted_mode_logs_the_mode_and_nothing_about_the_address(capsys):
    env = {
        "CC_ALLOWED_HOSTS": "testserver",
        "CC_AZMCP_MODE": "http",
        "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/",
        "CC_AZMCP_AUDIENCE": FAKE_AUDIENCE,
        "CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID,
    }
    try:
        with TestClient(create_app(Settings.from_env(env), env=env)) as client:
            assert client.get("/api/health").json()["azureConnectivity"] == "http-managed-identity"
    finally:
        logs.configure(silent=False)
    written = capsys.readouterr().err
    started = json.loads(written.splitlines()[0])
    assert started["event"] == "startup" and started["azmcp"] == "http"
    assert "example.test" not in written and FAKE_AUDIENCE not in written and FAKE_IDENTITY_CLIENT_ID not in written


def start(env_extra: dict[str, str]) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AZURE_", "CC_", "IDENTITY_"))}
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "cloud_crawler_appliance"], env=env, capture_output=True, text=True, timeout=60
    )


def test_a_fresh_process_refuses_a_half_finished_hosted_setup_and_names_the_setting():
    address = "https://hcw-sample-azmcp.example.test/"
    for extra, names in (
        ({"CC_AZMCP_MODE": "http"}, "CC_AZMCP_URL"),
        ({"CC_AZMCP_MODE": "http", "CC_AZMCP_URL": address}, "CC_AZMCP_AUDIENCE"),
        ({"CC_AZMCP_URL": address}, "CC_AZMCP_MODE is not http"),
        ({"CC_AZMCP_MODE": "http", "CC_AZMCP_URL": address, "CC_AZMCP_AUTH": "none"}, "CC_AZMCP_AUTH=none"),
    ):
        completed = start(extra)
        assert completed.returncode == 3, extra
        line = json.loads(completed.stderr.strip().splitlines()[-1])
        assert line["event"] == "startup_refused" and names in line["reason"]
        assert "example.test" not in completed.stderr


def test_a_fresh_process_in_the_hosted_mode_is_still_refused_under_a_client_secret():
    completed = start(
        {
            "CC_AZMCP_MODE": "http",
            "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/",
            "CC_AZMCP_AUDIENCE": FAKE_AUDIENCE,
            "CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID,
            "AZURE_CLIENT_SECRET": "not-a-real-secret-00000000",
        }
    )
    assert completed.returncode == 3
    line = json.loads(completed.stderr.strip().splitlines()[-1])
    assert line["event"] == "startup_refused" and "AZURE_CLIENT_SECRET" in line["reason"]
    assert "not-a-real-secret" not in completed.stderr
