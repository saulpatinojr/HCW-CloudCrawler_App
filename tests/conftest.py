from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import uvicorn
from cloud_crawler_core.ledger import InMemoryLedger
from hosted_fakes import (
    FAKE_AUDIENCE,
    FAKE_IDENTITY_CLIENT_ID,
    FAKE_IDENTITY_HEADER,
    FakeAzureMcp,
    FakeIdentityEndpoint,
)
from mcp.client import Client

from cloud_crawler_appliance.api import create_app
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_server import build_mcp_server

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
RECORDINGS = SAMPLES / "azure-mcp"


@pytest.fixture
def sample_export() -> dict:
    return json.loads((SAMPLES / "sample-resource-graph.json").read_text(encoding="utf-8"))


@pytest.fixture
def sample_decision() -> dict:
    return json.loads((SAMPLES / "decision-zone-redundancy.json").read_text(encoding="utf-8"))


@pytest.fixture
def wave_one_decision() -> dict:
    return json.loads((SAMPLES / "decision-wave-one.json").read_text(encoding="utf-8"))


@pytest.fixture
def observations_decision() -> dict:
    return json.loads((SAMPLES / "decision-azure-observations.json").read_text(encoding="utf-8"))


@pytest.fixture
def made_decision():
    """`make(sample, **changes)`: the record `adr_create` makes of a sample, with a new id each time."""

    def make(sample: dict, **changes):
        async def create():
            ledger = InMemoryLedger()
            async with Client(build_mcp_server(ledger)) as client:
                await client.call_tool("adr_create", {"decision": sample})
            return next(iter(ledger.decisions.values()))

        # In a thread of its own: a test may ask for one while its own event loop runs.
        with ThreadPoolExecutor(1) as pool:
            record = pool.submit(asyncio.run, create()).result()
        return record.model_validate({**record.model_dump(), **changes})

    return make


@pytest.fixture
def quiet_env() -> dict[str, str]:
    return {"CC_LOG_SILENT": "1", "CC_ALLOWED_HOSTS": "testserver 127.0.0.1:* localhost:*"}


def serve(app):
    """Run `app` under uvicorn on a free loopback port for the duration of a test; yields the base URL."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)
    sock.close()


@pytest.fixture
def serve_app():
    """`start(app)` serves an app on a free loopback port and returns the base URL; every server stops at teardown."""
    running = []

    def start(app) -> str:
        generator = serve(app)
        url = next(generator)
        running.append(generator)
        return url

    yield start
    for generator in running:
        next(generator, None)


@pytest.fixture
def http_server(quiet_env):
    yield from serve(create_app(Settings.from_env(quiet_env), env=quiet_env))


@pytest.fixture
def recordings_dir() -> Path:
    return RECORDINGS


@pytest.fixture
def recorded_http_server(quiet_env):
    """The appliance with the recorded Azure MCP host, so `collection_run_azure` exists."""
    env = {**quiet_env, "CC_AZMCP_MODE": "recorded", "CC_AZMCP_RECORDINGS": str(RECORDINGS)}
    yield from serve(create_app(Settings.from_env(env), env=env))


# The hosted Azure MCP connection (ADR 0008): fixtures over the in-process fakes in `hosted_fakes.py`.


@pytest.fixture
def fake_azmcp() -> FakeAzureMcp:
    return FakeAzureMcp()


@pytest.fixture
def fake_identity() -> FakeIdentityEndpoint:
    return FakeIdentityEndpoint()


@pytest.fixture
def identity_env() -> dict[str, str]:
    """What Azure hands a container app that has a managed identity. Both values are made up."""
    return {"IDENTITY_ENDPOINT": "http://127.0.0.1:1/msi/token", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER}


@pytest.fixture
def http_host(fake_azmcp, fake_identity, identity_env):
    """`make(**overrides)` builds an `HttpAzureMcpHost` wired to the two fakes, in-process (no socket). The waits
    between retries are recorded in `make.sleeps` instead of slept."""
    import httpx2

    from cloud_crawler_appliance.mcp_host.host import HttpAzureMcpHost
    from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens

    sleeps: list[float] = []

    async def no_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    def make(*, auth: str = "managed-identity", env: dict | None = None, **overrides) -> HttpAzureMcpHost:
        tokens = None
        if auth == "managed-identity":
            tokens = ManagedIdentityTokens(
                audience=FAKE_AUDIENCE,
                client_id=FAKE_IDENTITY_CLIENT_ID,
                env=identity_env if env is None else env,
                transport=httpx2.MockTransport(fake_identity.handle),
            )
        return HttpAzureMcpHost(
            overrides.pop("url", "https://hcw-sample-azmcp.example.test/"),
            auth=auth,
            tokens=tokens,
            transport=httpx2.MockTransport(fake_azmcp.handle),
            sleep=no_sleep,
            **overrides,
        )

    make.sleeps = sleeps
    return make
