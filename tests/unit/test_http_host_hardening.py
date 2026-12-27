"""The hosted Azure MCP connection under hostile or broken answers (ADR 0008, review of the first implementation).

Three groups. What a server's answer can break never escapes as anything but a fixed code, and never costs the run its
record. The guards that keep the token and the identity header from going anywhere else each have a test that fails
when the guard is removed. And nothing waits without limit: one request has a total time, and a second run does not
queue forever. Everything runs against the in-process fakes in `tests/hosted_fakes.py`, except one test that uses
loopback sockets to prove that a proxy named in the environment is never used."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import IdentityMode
from hosted_fakes import (
    FAKE_AUDIENCE,
    FAKE_IDENTITY_CLIENT_ID,
    FAKE_IDENTITY_HEADER,
    FAKE_TOKEN,
    FAKE_TOKEN_2,
    FakeAzureMcp,
    FakeIdentityEndpoint,
    loopback_app,
)
from mcp.client import Client

from cloud_crawler_appliance.config import (
    MAX_AZMCP_CONNECT_TIMEOUT_SECONDS,
    MAX_AZMCP_READ_TIMEOUT_SECONDS,
    Settings,
)
from cloud_crawler_appliance.mcp_host import (
    RUN_FAILURE_TEXT,
    HostError,
    HttpAzureMcpHost,
    RecordedAzureMcpHost,
    ToolResult,
    collect,
    is_pinned_version,
)
from cloud_crawler_appliance.mcp_host import host as host_module
from cloud_crawler_appliance.mcp_host import identity as identity_module
from cloud_crawler_appliance.mcp_host.host import StdioAzureMcpHost, evidence_from_result
from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens
from cloud_crawler_appliance.mcp_server import build_mcp_server
from cloud_crawler_appliance.security import logging as logs

ROOT = Path(__file__).resolve().parents[2]
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ACTOR = "00000000-0000-0000-0000-000000000011"
NOW = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)
URL = "https://hcw-sample-azmcp.example.test/"
ELSEWHERE = "hcw-sample-elsewhere.example.test"
GROUPS = {"subscription": SUBSCRIPTION}


@pytest.fixture(autouse=True)
def quiet_logs():
    logs.configure(silent=True)
    yield
    logs.configure(silent=False)


def code_of(awaitable) -> str:
    with pytest.raises(HostError) as raised:
        asyncio.run(awaitable)
    return raised.value.code


async def opened(host: HttpAzureMcpHost) -> None:
    async with host:
        pass


async def one_call(host: HttpAzureMcpHost, tool: str = "group_list", arguments: dict | None = None):
    async with host:
        return await host.call(tool, GROUPS if arguments is None else arguments)


def events(payload: str, *, sep: str = "\n") -> httpx2.Response:
    return httpx2.Response(
        200, headers={"content-type": "text/event-stream"}, content=f"event: message{sep}data: {payload}{sep}{sep}"
    )


def answer_with(result: dict, **kwargs):
    """A scripted step: answer the request with `result`, as one server-sent event."""

    def step(request: httpx2.Request) -> httpx2.Response:
        request_id = json.loads(request.content)["id"]
        return events(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}, **kwargs))

    return step


def raw_answer(text_for_id):
    """A scripted step: answer with whatever text `text_for_id(request id)` returns, as plain JSON."""

    def step(request: httpx2.Request) -> httpx2.Response:
        request_id = json.loads(request.content)["id"]
        return httpx2.Response(200, headers={"content-type": "application/json"}, content=text_for_id(request_id))

    return step


def nested(depth: int) -> dict:
    value: dict = {"leaf": 1}
    for _ in range(depth):
        value = {"a": value}
    return value


INITIALIZED = {"protocolVersion": "2025-11-25", "serverInfo": {"name": "Azure MCP Server", "version": "3.0.0"}}

# --------------------------------------------------------------------------- M1: no answer breaks the run's record


def test_an_answer_nested_too_deeply_to_parse_is_a_fixed_code(http_host, fake_azmcp):
    # 200,000 opening brackets: far under the size limit, and more than the JSON parser will descend into.
    bomb = raw_answer(lambda request_id: "[" * 200_000)
    fake_azmcp.plan = [bomb]
    assert code_of(opened(http_host())) == "server_version"

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [bomb]
            with pytest.raises(HostError) as raised:
                await host.call("group_list", GROUPS)
            return raised.value.code, await host.call("subscription_list", {})

    code, after = asyncio.run(run())
    assert code == "tool_error" and after.is_error is False  # and the connection is still usable


def test_a_run_keeps_its_record_when_a_later_tool_answers_something_unparseable(http_host, fake_azmcp):
    # The case the review found: first tool fine, second tool a nested body. The run used to abort with no record
    # while one evidence record stayed behind. Now it is an ordinary mid-run failure.
    ledger = InMemoryLedger()

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = ["ok", raw_answer(lambda request_id: "[" * 200_000)]
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    # group_list is the one that broke; without the groups, the list of what is in them is missing as well
    assert [s.tool for s in run.sources if s.status == "tool_error"] == ["group_list", "group_resource_list"]
    assert run.errors == ["tool_error"] * 2
    assert [s.status for s in run.sources] == ["ok", "tool_error", *["ok"] * 7, "tool_error"]
    assert run.summary == {"evidence": 8, "rows": run.summary["rows"], "errors": 2} and len(ledger.evidence) == 8
    assert {e.collectionRunId for e in ledger.evidence.values()} == {run.runId}  # every record belongs to this run


def test_a_result_nested_too_deeply_to_store_is_a_fixed_code_and_the_run_goes_on(http_host, fake_azmcp):
    # 3,000 levels: the parser reads it, but hashing and redacting it would run out of stack.
    deep = json.dumps(nested(3_000))
    ledger = InMemoryLedger()

    def step(request_id: int) -> str:
        return f'{{"jsonrpc":"2.0","id":{request_id},"result":{{"content":[],"structuredContent":{deep}}}}}'

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = ["ok", raw_answer(step)]
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    refused = [(s.tool, s.status) for s in run.sources if s.status != "ok"]
    assert refused == [("group_list", "too_large"), ("group_resource_list", "tool_error")]
    assert run.errors == ["too_large", "tool_error"]
    assert len(ledger.evidence) == 8 and run.summary["evidence"] == 8


def test_the_tool_answers_a_run_record_with_the_code_not_an_exception(http_host, fake_azmcp):
    ledger = InMemoryLedger()

    async def run():
        async with Client(build_mcp_server(ledger, host=http_host())) as client:
            fake_azmcp.plan = ["ok", "ok", raw_answer(lambda request_id: "[" * 200_000)]  # initialize, tool 1, tool 2
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    answer = asyncio.run(run())
    assert answer.is_error is False, answer.content
    record = answer.structured_content["run"]
    assert record["errors"] == ["tool_error"] * 2 and record["summary"]["evidence"] == 8 == len(ledger.evidence)
    assert [s["status"] for s in record["sources"]] == ["ok", "tool_error", *["ok"] * 7, "tool_error"]


def test_a_result_the_engine_refuses_is_recorded_by_the_engines_code_on_every_host(recordings_dir):
    # Shared by all three hosts (`evidence_from_result`). Two resource groups against a limit of one row.
    ledger = InMemoryLedger()
    host = RecordedAzureMcpHost.from_directory(recordings_dir)
    run = asyncio.run(collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW, max_rows=1))
    assert "too_many_rows" in run.errors and len(run.errors) == run.summary["errors"]
    assert len(ledger.evidence) == run.summary["evidence"] == 10 - len(run.errors)
    assert [s.status for s in run.sources][1] == "too_many_rows"
    # a row the engine cannot read is refused the same way, with the engine's own code and no row text
    with pytest.raises(HostError) as raised:
        evidence_from_result(
            ToolResult("group_list", GROUPS, {"groups": [{"location": "centralus"}]}, "", "", "", ""),
            identity_mode=IdentityMode.NONE,
            now=NOW,
        )
    assert raised.value.code == "invalid_request" and "centralus" not in str(raised.value)
    assert raised.value.__suppress_context__ is True


def test_anything_unforeseen_in_reading_an_answer_is_a_tool_error(http_host, monkeypatch):
    async def run(error: BaseException):
        async with http_host() as host:

            async def broken(method, params):
                raise error

            monkeypatch.setattr(host, "_request", broken)
            await host.call("group_list", GROUPS)

    assert code_of(run(RuntimeError("something nobody planned for"))) == "tool_error"
    assert code_of(run(KeyError("content"))) == "tool_error"
    assert code_of(run(HostError("server_timeout", "kept as it is"))) == "server_timeout"


@pytest.mark.parametrize("error", [asyncio.CancelledError(), KeyboardInterrupt()])
def test_a_cancellation_or_an_interrupt_is_never_swallowed(http_host, monkeypatch, error):
    async def run():
        host = http_host()
        await host.__aenter__()

        async def stopped(method, params):
            raise error

        monkeypatch.setattr(host, "_request", stopped)
        try:
            await host.call("group_list", GROUPS)
        finally:
            await host.__aexit__(None, None, None)

    with pytest.raises(type(error)):
        asyncio.run(run())


@pytest.mark.parametrize(
    "result", [{}, {"content": []}, {"content": [{"type": "text", "text": ""}]}, {"isError": False}]
)
def test_an_answer_that_says_nothing_is_not_stored_as_an_observation(http_host, fake_azmcp, result):
    ledger = InMemoryLedger()

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [answer_with(result)]
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    assert run.errors == ["tool_error"] and len(ledger.evidence) == 9
    assert run.sources[0].tool == "subscription_list" and run.sources[0].status == "tool_error"
    assert not [e for e in ledger.evidence.values() if e.payload == {"content": ""}]


@pytest.mark.parametrize("expires_on", ["9" * 400, "9" * 5000, "1e400", "-" + "9" * 400])
def test_an_expiry_too_large_to_be_a_time_is_treated_as_not_known(http_host, fake_identity, expires_on):
    fake_identity.expires_on = expires_on
    host = http_host()
    assert asyncio.run(one_call(host)).is_error is False
    assert asyncio.run(one_call(host)).is_error is False
    assert len(fake_identity.requests) >= 2  # never kept: asked again for the next run


def test_an_identity_answer_nested_too_deeply_is_identity_unavailable(http_host, fake_identity, fake_azmcp):
    fake_identity.plan = [lambda request: httpx2.Response(200, content="[" * 200_000)]
    assert code_of(opened(http_host())) == "identity_unavailable" and fake_azmcp.requests == []


# ------------------------------------------------------------------- M2: the token and the header go nowhere else


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_from_the_server_is_never_followed(http_host, fake_azmcp, status):
    redirect = lambda request: httpx2.Response(status, headers={"Location": f"https://{ELSEWHERE}/mcp"})  # noqa: E731
    fake_azmcp.plan = [redirect]
    assert code_of(opened(http_host())) == "server_unreachable"

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [redirect]
            await host.call("group_list", GROUPS)

    assert code_of(run()) == "server_unreachable"
    # the fake sees every request the client makes, whatever its address: none went to the other host
    assert {r["host"] for r in fake_azmcp.requests} == {"hcw-sample-azmcp.example.test"}
    assert not [r for r in fake_azmcp.requests if FAKE_TOKEN in str(r) and r["host"] == ELSEWHERE]


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_from_the_identity_endpoint_is_never_followed(http_host, fake_identity, fake_azmcp, status):
    fake_identity.plan = [lambda request: httpx2.Response(status, headers={"Location": f"http://{ELSEWHERE}/token"})]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert [r["host"] for r in fake_identity.requests] == ["127.0.0.1"]  # one request, to the endpoint itself
    assert fake_azmcp.requests == []


class CountingProxy:
    """Something listening on a loopback port that counts the connections it is offered and answers none."""

    def __init__(self) -> None:
        self.connections = 0
        self._socket = socket.socket()
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(16)
        self._socket.settimeout(0.1)
        self.address = f"http://127.0.0.1:{self._socket.getsockname()[1]}"
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                connection, _ = self._socket.accept()
            except OSError:
                continue
            self.connections += 1
            connection.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._socket.close()


def test_a_proxy_named_in_the_environment_is_never_used(serve_app, monkeypatch):
    # Real sockets, no injected transport: the fake server and the fake identity endpoint listen on 127.0.0.1, and the
    # environment names a proxy for everything. With the guard, both requests go straight to their address and the
    # proxy is offered nothing. Without it, the token or the identity header would be handed to the proxy.
    azmcp, identity = FakeAzureMcp(accept={FAKE_TOKEN}), FakeIdentityEndpoint()
    far = serve_app(loopback_app(azmcp, identity))
    proxy = CountingProxy()
    try:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            monkeypatch.setenv(name, proxy.address)
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
        env = {"IDENTITY_ENDPOINT": f"{far}/msi/token", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER}
        settings = Settings.from_env(
            {
                "CC_AZMCP_MODE": "http",
                "CC_AZMCP_URL": f"{far}/",
                "CC_AZMCP_AUDIENCE": FAKE_AUDIENCE,
                "CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID,
                "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "2",
                "CC_AZMCP_READ_TIMEOUT_SECONDS": "10",
            }
        )
        result = asyncio.run(one_call(HttpAzureMcpHost.from_settings(settings, env)))
    finally:
        proxy.close()
    assert result.is_error is False and len(result.structured["groups"]) == 2
    assert proxy.connections == 0
    assert azmcp.methods == ["initialize", "tools/call"] and len(identity.requests) == 1


def test_the_identity_header_never_reaches_the_server_and_the_token_never_reaches_the_identity_endpoint(
    http_host, fake_azmcp, fake_identity
):
    fake_azmcp.accept = {FAKE_TOKEN_2}  # so the run includes a refusal, a fresh token and a second try

    async def run():
        async with http_host() as host:
            return await collect(host, InMemoryLedger(), subscription_id=SUBSCRIPTION, now=NOW)

    asyncio.run(run())
    assert len(fake_azmcp.requests) == 13 and len(fake_identity.requests) == 2
    for request in fake_azmcp.requests:
        assert "x-identity-header" not in request["headers"]
        assert FAKE_IDENTITY_HEADER not in json.dumps(request)
    for request in fake_identity.requests:
        assert "authorization" not in request["headers"]
        assert FAKE_TOKEN not in json.dumps(request) and FAKE_TOKEN_2 not in json.dumps(request)


def test_no_request_leaves_for_the_server_before_a_token_is_held(fake_azmcp, fake_identity, identity_env):
    # One timeline for both fakes. Every request to the server must come after a token was handed out, and must
    # carry that token.
    timeline: list[str] = []

    def identity(request):
        timeline.append("token")
        return fake_identity.handle(request)

    def server(request):
        timeline.append("server:" + request.headers.get("authorization", "<no token>"))
        return fake_azmcp.handle(request)

    tokens = ManagedIdentityTokens(
        audience=FAKE_AUDIENCE,
        client_id=FAKE_IDENTITY_CLIENT_ID,
        env=identity_env,
        transport=httpx2.MockTransport(identity),
    )
    host = HttpAzureMcpHost(URL, tokens=tokens, transport=httpx2.MockTransport(server))
    asyncio.run(one_call(host))
    assert timeline == ["token", f"server:Bearer {FAKE_TOKEN}", f"server:Bearer {FAKE_TOKEN}"]


class WatchedBody(httpx2.AsyncByteStream):
    """A response body that notes whether anybody read it."""

    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.read = 0
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            self.read += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize("status", [401, 403, 404, 500, 502])
def test_the_body_of_a_refusal_from_the_server_is_never_read(http_host, fake_azmcp, status):
    body = WatchedBody([b"what the far end says when it refuses", b"more of it"])
    fake_azmcp.plan = [lambda request: httpx2.Response(status, stream=body)]
    host = http_host(auth="none", url="http://127.0.0.1:5008/")
    assert code_of(opened(host)) in {"server_auth", "server_unreachable"}
    assert body.read == 0 and body.closed is True


@pytest.mark.parametrize("status", [400, 401, 403, 500])
def test_the_body_of_a_refusal_from_the_identity_endpoint_is_never_read(http_host, fake_identity, status):
    body = WatchedBody([b"what the endpoint says when it refuses"])
    fake_identity.plan = [lambda request: httpx2.Response(status, stream=body)]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert body.read == 0 and body.closed is True


def test_a_token_is_dropped_before_the_longest_call_could_outlive_it():
    longest_call = MAX_AZMCP_CONNECT_TIMEOUT_SECONDS + MAX_AZMCP_READ_TIMEOUT_SECONDS
    assert (MAX_AZMCP_CONNECT_TIMEOUT_SECONDS, MAX_AZMCP_READ_TIMEOUT_SECONDS) == (30, 230)
    assert longest_call + 30 <= identity_module.REFRESH_MARGIN_SECONDS


def test_the_identity_answer_is_capped_while_it_is_read(http_host, fake_identity, fake_azmcp):
    # 64 KiB is the limit. The body offers 100 chunks of 16 KiB; reading stops as soon as the limit is passed.
    body = WatchedBody([b" " * 16_384] * 100)
    fake_identity.plan = [lambda request: httpx2.Response(200, stream=body)]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert body.read == 5 and body.closed is True and fake_azmcp.requests == []


# ---------------------------------------------------------------------------------- M3: nothing waits without limit


class Drip(httpx2.AsyncByteStream):
    """A body that sends a few bytes every few hundredths of a second and never finishes: each read is quick, so a
    per-read timeout never trips."""

    def __init__(self) -> None:
        self.sent = 0

    async def __aiter__(self):
        while True:
            await asyncio.sleep(0.02)
            self.sent += 1
            yield b" "

    async def aclose(self) -> None:
        return None


def test_a_server_that_drips_its_answer_is_cut_off_after_the_total_time(http_host, fake_azmcp):
    drip = Drip()
    slow = lambda request: httpx2.Response(200, headers={"content-type": "application/json"}, stream=drip)  # noqa: E731

    async def run():
        async with http_host(read_timeout_seconds=0.3) as host:
            fake_azmcp.plan = [slow]
            started = time.monotonic()
            with pytest.raises(HostError) as raised:
                await host.call("group_list", GROUPS)
            took = time.monotonic() - started
            return raised.value.code, took, await host.call("subscription_list", {})

    code, took, after = asyncio.run(run())
    assert code == "server_timeout" and 0.25 <= took < 5 and drip.sent >= 5
    assert after.is_error is False  # the next tool of the run is still called


def test_a_dripping_open_is_cut_off_too_and_is_not_tried_again(http_host, fake_azmcp):
    fake_azmcp.plan = [lambda request: httpx2.Response(200, stream=Drip())]
    assert code_of(opened(http_host(read_timeout_seconds=0.2))) == "server_timeout"
    assert fake_azmcp.methods == ["initialize"] and http_host.sleeps == []


def test_a_dripping_identity_endpoint_is_cut_off(http_host, fake_identity, fake_azmcp, monkeypatch):
    monkeypatch.setattr(identity_module, "IDENTITY_TOTAL_TIMEOUT_SECONDS", 0.2)
    fake_identity.plan = [lambda request: httpx2.Response(200, stream=Drip())]
    started = time.monotonic()
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert time.monotonic() - started < 5 and fake_azmcp.requests == []


def test_a_second_run_does_not_wait_without_limit_for_the_first(http_host, fake_azmcp):
    host = http_host(busy_wait_seconds=0.1)

    async def run():
        first_is_in, let_first_go = asyncio.Event(), asyncio.Event()

        async def first():
            async with host:
                first_is_in.set()
                await let_first_go.wait()
                return await host.call("group_list", GROUPS)

        task = asyncio.create_task(first())
        await first_is_in.wait()
        started = time.monotonic()
        with pytest.raises(HostError) as raised:
            async with host:
                pytest.fail("a second run must not get the host while the first holds it")
        waited = time.monotonic() - started
        let_first_go.set()
        finished = await task
        later = await one_call(host, "subscription_list", {})  # once the first run is done, the host is free again
        return raised.value, waited, finished, later

    error, waited, finished, later = asyncio.run(run())
    assert error.code == "overloaded" and 0.08 <= waited < 3
    assert finished.is_error is False and later.is_error is False
    assert fake_azmcp.methods == ["initialize", "tools/call", "initialize", "tools/call"]
    assert "overloaded" in RUN_FAILURE_TEXT and "no evidence was written" in RUN_FAILURE_TEXT["overloaded"]


def test_a_busy_host_answers_the_tool_with_the_code_and_writes_nothing(http_host):
    host = http_host(busy_wait_seconds=0.05)
    ledger = InMemoryLedger()

    async def run():
        async with host, Client(build_mcp_server(ledger, host=host)) as client:
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    answer = asyncio.run(run())
    text = "".join(getattr(item, "text", "") for item in answer.content)
    assert answer.is_error is True and "overloaded: " in text and "no evidence was written" in text
    assert len(ledger.evidence) == 0


def test_the_wait_for_a_busy_host_is_short_by_default():
    assert 1 <= host_module.BUSY_WAIT_SECONDS <= 10
    assert HttpAzureMcpHost(URL, auth="none")._busy_wait_seconds == host_module.BUSY_WAIT_SECONDS


def test_the_host_is_freed_even_when_closing_the_connection_fails(http_host, fake_azmcp):
    host = http_host(busy_wait_seconds=0.05)

    async def run():
        with pytest.raises(RuntimeError, match="close failed"):
            async with host:

                async def broken_close():
                    raise RuntimeError("close failed")

                host._client.aclose = broken_close
        assert not host._busy.locked() and host._client is None
        return await one_call(host)  # the next run does not wait forever

    assert asyncio.run(run()).is_error is False


def test_the_host_is_freed_when_opening_fails_and_closing_fails_as_well(http_host, fake_azmcp, monkeypatch):
    host = http_host(busy_wait_seconds=0.05)
    fake_azmcp.version = "4.0.0"

    async def broken_close(self):
        raise RuntimeError("close failed")

    async def run():
        monkeypatch.setattr(httpx2.AsyncClient, "aclose", broken_close)
        with pytest.raises(RuntimeError, match="close failed"):
            await opened(host)
        monkeypatch.undo()
        assert not host._busy.locked()
        fake_azmcp.version = "3.0.0"
        return await one_call(host)

    assert asyncio.run(run()).is_error is False


# ------------------------------------------------------------------------------------ L2: reading an event stream


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e"])
def test_a_result_whose_text_holds_an_unusual_line_character_is_read_whole(http_host, fake_azmcp, separator):
    # These characters may sit unescaped inside a JSON string. They are not line ends in an event stream.
    text = f"first{separator}second"
    fake_azmcp.extra_results["group_list"] = {
        "content": [{"type": "text", "text": text}],
        "structuredContent": {"groups": [], "note": text},
    }
    step = answer_with(fake_azmcp.extra_results["group_list"], ensure_ascii=False)

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [step]
            return await host.call("group_list", GROUPS)

    result = asyncio.run(run())
    assert result.text == text and result.structured["note"] == text


@pytest.mark.parametrize("sep", ["\n", "\r\n", "\r"])
def test_every_standard_line_end_of_an_event_stream_is_understood(http_host, fake_azmcp, sep):
    def step(request):
        request_id = json.loads(request.content)["id"]
        return events(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": INITIALIZED}), sep=sep)

    fake_azmcp.plan = [step]
    assert asyncio.run(one_call(http_host())).is_error is False


@pytest.mark.parametrize("content_type", ["text/event-stream", "application/json"])
def test_a_leading_byte_order_mark_is_dropped(http_host, fake_azmcp, content_type):
    def step(request):
        message = json.dumps({"jsonrpc": "2.0", "id": json.loads(request.content)["id"], "result": INITIALIZED})
        text = f"data: {message}\n\n" if content_type == "text/event-stream" else message
        return httpx2.Response(200, headers={"content-type": content_type}, content=b"\xef\xbb\xbf" + text.encode())

    fake_azmcp.plan = [step]
    assert asyncio.run(one_call(http_host())).is_error is False


# ------------------------------------------------------------------- L3: what the server says about itself is checked


@pytest.mark.parametrize(
    "described",
    [
        {**INITIALIZED, "protocolVersion": "2025-11-25\r\nX-Injected: 1"},
        {**INITIALIZED, "protocolVersion": "2025-11-25\n"},
        {**INITIALIZED, "protocolVersion": " 2025-11-25"},
        {**INITIALIZED, "protocolVersion": "latest"},
        {**INITIALIZED, "protocolVersion": "2025-11-250"},
        {**INITIALIZED, "protocolVersion": 20251125},
        {**INITIALIZED, "protocolVersion": ""},
        {"serverInfo": INITIALIZED["serverInfo"]},
        {**INITIALIZED, "serverInfo": {"name": "x" * 201, "version": "3.0.0"}},
        {**INITIALIZED, "serverInfo": {"name": "x" * 100_000, "version": "3.0.0"}},
        {**INITIALIZED, "serverInfo": {"name": "Azure\nMCP", "version": "3.0.0"}},
        {**INITIALIZED, "serverInfo": {"name": ["Azure MCP Server"], "version": "3.0.0"}},
        {**INITIALIZED, "serverInfo": {"name": None, "version": "3.0.0"}},
    ],
)
def test_a_server_that_describes_itself_in_an_odd_shape_is_refused(http_host, fake_azmcp, described):
    fake_azmcp.plan = [answer_with(described)]
    host = http_host()
    assert code_of(opened(host)) == "server_version"
    assert fake_azmcp.methods == ["initialize"] and host._protocol_version == "" and host._server_name == ""


def test_a_name_of_two_hundred_characters_is_the_longest_accepted(http_host, fake_azmcp):
    fake_azmcp.plan = [answer_with({**INITIALIZED, "serverInfo": {"name": "x" * 200, "version": "3.0.0"}})]
    assert asyncio.run(one_call(http_host())).server_name == "x" * 200


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_a_number_that_is_not_json_is_refused(http_host, fake_azmcp, constant):
    def body(request_id: int) -> str:
        cost = f'"cost":{constant}'
        return f'{{"jsonrpc":"2.0","id":{request_id},"result":{{"structuredContent":{{"groups":[],{cost}}}}}}}'

    fake_azmcp.plan = [raw_answer(body)]
    assert code_of(opened(http_host())) == "server_version"

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [raw_answer(body)]
            await host.call("group_list", GROUPS)

    assert code_of(run()) == "tool_error"


# ------------------------------------------------------------------------------ L4: exactly the pinned version


@pytest.mark.parametrize(
    ("version", "pinned"),
    [
        ("3.0.0", True),
        ("3.0.0+6369a8a7a9822e804f4986f67619dfcd28fc815b", True),
        ("3.0.0+build.7-rc", True),
        ("3.0.01", False),
        ("3.0.00", False),
        ("3.0.0-beta-evil", False),
        ("3.0.0-beta.1", False),
        ("3.0.0.1", False),
        ("3.0.0 ", False),
        ("3.0.0\n", False),
        ("3.0.0+", False),
        ("3.0.0+a b", False),
        ("3.0.0+" + "a" * 129, False),
        ("v3.0.0", False),
        ("30.0.0", False),
        ("4.0.0", False),
        ("", False),
        (None, False),
        (300, False),
    ],
)
def test_the_pinned_version_is_exactly_three_zero_zero_with_optional_build_metadata(version, pinned):
    assert is_pinned_version(version) is pinned


@pytest.mark.parametrize("version", ["3.0.01", "3.0.0-beta-evil", "3.0.0.1"])
def test_both_hosts_refuse_a_version_that_only_starts_like_the_pin(http_host, fake_azmcp, monkeypatch, version):
    fake_azmcp.version = version
    assert code_of(opened(http_host())) == "server_version"

    class Info:
        name = "Azure MCP Server"

    Info.version = version
    closed = []

    class FakeClient:
        server_info = Info()

        def __init__(self, params, *, read_timeout_seconds):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            closed.append(True)

    monkeypatch.setattr(host_module, "Client", FakeClient)
    monkeypatch.setattr(host_module, "server_params", lambda env=None: object())
    assert code_of(StdioAzureMcpHost().__aenter__()) == "server_version" and closed == [True]


def test_every_recording_and_the_snapshot_name_a_pinned_version(recordings_dir):
    for path in sorted(recordings_dir.glob("*.json")):
        assert is_pinned_version(json.loads(path.read_text(encoding="utf-8"))["serverInfo"]["version"]), path.name
    snapshot = json.loads((ROOT / "tests/contract/snapshots/azmcp-3.0.0-tools.json").read_text(encoding="utf-8"))
    assert is_pinned_version(snapshot["serverVersion"])
