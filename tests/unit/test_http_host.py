"""The hosted Azure MCP connection (ADR 0008, decision 3): the settings and each start-up refusal, the HTTP host
(allow-list, version check, the request it sends, each error code, the two single retries) and the managed identity
token request. Everything runs against the in-process fakes in `tests/hosted_fakes.py`: no socket, no Azure, no real
token."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx2
import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import IdentityMode
from hosted_fakes import FAKE_AUDIENCE, FAKE_IDENTITY_CLIENT_ID, FAKE_IDENTITY_HEADER, FAKE_TOKEN, FAKE_TOKEN_2

from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.edition import azure_connectivity
from cloud_crawler_appliance.mcp_host import ALLOWED_TOOLS, RUN_FAILURE_TEXT, HostError, HttpAzureMcpHost, collect
from cloud_crawler_appliance.mcp_host.collect import standard_sequence
from cloud_crawler_appliance.mcp_host.contract import NAMESPACES, NEVER_PASSED_WHEN_HOSTED, http_server_args
from cloud_crawler_appliance.mcp_host.host import OPEN_RETRY_DELAY_SECONDS, evidence_from_result
from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens
from cloud_crawler_appliance.security import logging as logs

SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
NOW = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)
URL = "https://hcw-sample-azmcp.example.test/"
HOSTED = {
    "CC_AZMCP_MODE": "http",
    "CC_AZMCP_URL": URL,
    "CC_AZMCP_AUDIENCE": FAKE_AUDIENCE,
    "CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID,
}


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
        return await host.call(tool, {"subscription": SUBSCRIPTION} if arguments is None else arguments)


# ------------------------------------------------------------------------------------------------------- settings


def test_http_mode_settings_and_defaults():
    settings = Settings.from_env(HOSTED)
    assert settings.azmcp_mode == "http" and settings.azmcp_url == URL
    assert settings.azmcp_auth == "managed-identity"  # the default with http
    assert settings.azmcp_audience == FAKE_AUDIENCE and settings.azmcp_identity_client_id == FAKE_IDENTITY_CLIENT_ID
    assert (settings.azmcp_connect_timeout_seconds, settings.azmcp_read_timeout_seconds) == (5, 180)
    tuned = Settings.from_env(
        {**HOSTED, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "30", "CC_AZMCP_READ_TIMEOUT_SECONDS": "230"}
    )
    assert (tuned.azmcp_connect_timeout_seconds, tuned.azmcp_read_timeout_seconds) == (30, 230)
    # the default mode is still off, and the other modes are untouched
    assert Settings.from_env({}).azmcp_mode == "off" and Settings.from_env({}).azmcp_auth == ""
    assert Settings.from_env({"CC_AZMCP_MODE": "stdio"}).azmcp_mode == "stdio"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8080/", "http://localhost:5008", "https://localhost/mcp"])
def test_a_local_test_server_may_be_plain_http_and_may_have_no_sign_in(url):
    local = Settings.from_env({"CC_AZMCP_MODE": "http", "CC_AZMCP_URL": url, "CC_AZMCP_AUTH": "none"})
    assert local.azmcp_auth == "none"
    # managed-identity against a local address is allowed too (a local fake of both sides)
    assert Settings.from_env({**HOSTED, "CC_AZMCP_URL": url}).azmcp_auth == "managed-identity"


@pytest.mark.parametrize(
    ("env", "says"),
    [
        ({"CC_AZMCP_MODE": "http"}, "needs CC_AZMCP_URL"),
        ({**HOSTED, "CC_AZMCP_URL": "http://hcw-sample-azmcp.example.test/"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "http://127.0.0.1.example.test/"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "http://[::1]:8080/"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "ftp://hcw-sample-azmcp.example.test/"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "hcw-sample-azmcp.example.test"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "https:///mcp"}, "must start with https://"),
        ({**HOSTED, "CC_AZMCP_URL": "https://someone@hcw-sample-azmcp.example.test/"}, "user name"),
        ({**HOSTED, "CC_AZMCP_URL": "https://someone:word@hcw-sample-azmcp.example.test/"}, "user name"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/?x=1"}, "query"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/?"}, "query"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/#x"}, "fragment"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test/a b"}, "without spaces"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test\\@127.0.0.1/"}, "without spaces"),
        ({**HOSTED, "CC_AZMCP_URL": "https://hcw-sample-azmcp.example.test:99999/"}, "not a valid web address"),
        ({**HOSTED, "CC_AZMCP_URL": "https://" + "a" * 2050}, "without spaces"),
        ({**HOSTED, "CC_AZMCP_AUTH": "secret"}, "CC_AZMCP_AUTH must be one of"),
        ({**HOSTED, "CC_AZMCP_AUTH": "none"}, "only for a test server on this computer"),
        (
            {"CC_AZMCP_MODE": "http", "CC_AZMCP_URL": URL, "CC_AZMCP_AUTH": "none"},
            "only for a test server on this computer",
        ),
        (
            {**HOSTED, "CC_AZMCP_URL": "http://127.0.0.1:8080/", "CC_AZMCP_AUTH": "none"},
            "asks for no token, so remove: CC_AZMCP_AUDIENCE, CC_AZMCP_IDENTITY_CLIENT_ID",
        ),
        ({k: v for k, v in HOSTED.items() if k != "CC_AZMCP_AUDIENCE"}, "needs CC_AZMCP_AUDIENCE"),
        ({**HOSTED, "CC_AZMCP_AUDIENCE": FAKE_IDENTITY_CLIENT_ID}, "needs CC_AZMCP_AUDIENCE"),
        ({**HOSTED, "CC_AZMCP_AUDIENCE": "api://hcw-sample-azmcp"}, "needs CC_AZMCP_AUDIENCE"),
        ({**HOSTED, "CC_AZMCP_AUDIENCE": "https://management.azure.com/"}, "needs CC_AZMCP_AUDIENCE"),
        (
            {k: v for k, v in HOSTED.items() if k != "CC_AZMCP_IDENTITY_CLIENT_ID"},
            "needs CC_AZMCP_IDENTITY_CLIENT_ID",
        ),
        ({**HOSTED, "CC_AZMCP_IDENTITY_CLIENT_ID": "id-cc-appliance"}, "needs CC_AZMCP_IDENTITY_CLIENT_ID"),
        ({**HOSTED, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "0"}, "CONNECT_TIMEOUT_SECONDS must be between 1 and 30"),
        ({**HOSTED, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "31"}, "CONNECT_TIMEOUT_SECONDS must be between 1 and 30"),
        ({**HOSTED, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS": "five"}, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS must be"),
        ({**HOSTED, "CC_AZMCP_READ_TIMEOUT_SECONDS": "9"}, "READ_TIMEOUT_SECONDS must be between 10 and 230"),
        ({**HOSTED, "CC_AZMCP_READ_TIMEOUT_SECONDS": "231"}, "READ_TIMEOUT_SECONDS must be between 10 and 230"),
        ({**HOSTED, "CC_AZMCP_READ_TIMEOUT_SECONDS": "240"}, "READ_TIMEOUT_SECONDS must be between 10 and 230"),
        # a timeout out of range is refused whatever the mode, so a typing mistake is never silently ignored
        ({"CC_AZMCP_READ_TIMEOUT_SECONDS": "5"}, "READ_TIMEOUT_SECONDS must be between 10 and 230"),
        ({"CC_AZMCP_MODE": "https"}, "CC_AZMCP_MODE must be one of off, stdio, recorded, http"),
    ],
)
def test_start_up_refuses_a_bad_combination_and_says_why(env, says):
    with pytest.raises(ValueError) as raised:
        Settings.from_env(env)
    message = str(raised.value)
    assert says in message
    # the message names settings, never their values: it reaches the start-up log
    for value in env.values():
        if len(value) > 4 and value not in {"http", "https", "none", "secret"}:
            assert value not in message


@pytest.mark.parametrize("mode", ["off", "stdio", "recorded"])
@pytest.mark.parametrize(
    "stray",
    [
        {"CC_AZMCP_URL": URL},
        {"CC_AZMCP_AUTH": "managed-identity"},
        {"CC_AZMCP_AUTH": "none"},
        {"CC_AZMCP_AUDIENCE": FAKE_AUDIENCE},
        {"CC_AZMCP_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID},
    ],
)
def test_a_hosted_setting_with_another_mode_is_refused(mode, stray):
    # A half-finished setup must not look connected (ADR 0008, decision 3.2).
    with pytest.raises(ValueError, match="CC_AZMCP_MODE is not http: " + next(iter(stray))):
        Settings.from_env({"CC_AZMCP_MODE": mode, **stray})


def test_settings_built_directly_get_the_same_checks():
    with pytest.raises(ValueError, match="CC_AZMCP_MODE must be one of"):
        Settings(azmcp_mode="sidecar")
    with pytest.raises(ValueError, match="CC_AZMCP_MODE is not http"):
        Settings(azmcp_url=URL)
    with pytest.raises(ValueError, match="needs CC_AZMCP_URL"):
        Settings(azmcp_mode="http")


def test_health_names_the_hosted_mode():
    assert azure_connectivity("http") == "http-managed-identity"
    assert azure_connectivity("http", "managed-identity") == "http-managed-identity"
    # a local test server with no sign-in is never reported as a managed identity
    assert azure_connectivity("http", "none") == "http-local-test-no-identity"
    assert azure_connectivity("recorded", "none") == "recorded" and azure_connectivity("off") == "not-configured"


# ------------------------------------------------------------------------------------------- the host: the happy path


def test_host_opens_calls_and_closes(http_host, fake_azmcp, fake_identity):
    host = http_host()
    assert host.mode == "http" and host.auth == "managed-identity"
    assert host.identity_mode is IdentityMode.MANAGED_IDENTITY
    result = asyncio.run(one_call(host))
    assert result.tool == "group_list" and result.arguments == {"subscription": SUBSCRIPTION}
    assert len(result.structured["groups"]) == 2 and result.text == "2 resource groups" and result.is_error is False
    assert result.server_name == "Azure MCP Server" and result.server_version == "3.0.0+fake"
    assert result.protocol_version == "2025-11-25"
    assert fake_azmcp.methods == ["initialize", "tools/call"] and host._client is None  # closed again
    first, second = fake_azmcp.requests
    assert first["url"] == URL and first["headers"]["authorization"] == f"Bearer {FAKE_TOKEN}"
    assert first["headers"]["accept"] == "application/json, text/event-stream"
    assert first["headers"]["content-type"] == "application/json" and "mcp-protocol-version" not in first["headers"]
    assert first["params"]["protocolVersion"] == "2025-11-25"
    assert second["params"] == {"name": "group_list", "arguments": {"subscription": SUBSCRIPTION}}
    assert second["headers"]["mcp-protocol-version"] == "2025-11-25"
    assert second["headers"]["authorization"] == f"Bearer {FAKE_TOKEN}"
    assert len(fake_identity.requests) == 1  # one token, asked once, used for both requests
    assert http_host.sleeps == []


def test_host_reads_a_plain_json_answer_too(http_host, fake_azmcp):
    fake_azmcp.sse = False
    assert len(asyncio.run(one_call(http_host())).structured["groups"]) == 2


def test_host_without_sign_in_sends_no_token_and_says_so(http_host, fake_azmcp, fake_identity):
    host = http_host(auth="none", url="http://127.0.0.1:5008/")
    assert host.identity_mode is IdentityMode.NONE and host.auth == "none"
    asyncio.run(one_call(host))
    assert all("authorization" not in r["headers"] for r in fake_azmcp.requests)
    assert fake_identity.requests == []


def test_host_must_be_given_a_token_source_exactly_when_it_signs_in():
    with pytest.raises(ValueError):
        HttpAzureMcpHost(URL, auth="managed-identity", tokens=None)
    with pytest.raises(ValueError):
        HttpAzureMcpHost(URL, auth="none", tokens=ManagedIdentityTokens(audience=FAKE_AUDIENCE, client_id="x"))


def test_from_settings_builds_the_host_the_settings_describe(fake_azmcp, fake_identity, identity_env):
    settings = Settings.from_env({**HOSTED, "CC_AZMCP_READ_TIMEOUT_SECONDS": "20"})
    host = HttpAzureMcpHost.from_settings(
        settings,
        identity_env,
        transport=httpx2.MockTransport(fake_azmcp.handle),
        identity_transport=httpx2.MockTransport(fake_identity.handle),
    )
    assert host.identity_mode is IdentityMode.MANAGED_IDENTITY and host._timeout.read == 20
    assert host._timeout.connect == 5
    asyncio.run(one_call(host))
    assert fake_identity.requests[0]["params"]["resource"] == FAKE_AUDIENCE
    local = HttpAzureMcpHost.from_settings(
        Settings.from_env({"CC_AZMCP_MODE": "http", "CC_AZMCP_URL": "http://localhost:5008/", "CC_AZMCP_AUTH": "none"})
    )
    assert local.identity_mode is IdentityMode.NONE and local._tokens is None


def test_the_host_never_shows_its_address_or_token_when_printed(http_host):
    host = http_host()
    asyncio.run(one_call(host))
    shown = repr(host) + str(host) + repr(host._tokens) + str(vars(host._tokens).keys())
    assert "example.test" not in shown and FAKE_TOKEN not in shown and FAKE_AUDIENCE not in shown


# ------------------------------------------------------------------------ the host: allow-list, not open, version


def test_a_tool_off_the_allow_list_is_refused_before_any_request(http_host, fake_azmcp):
    async def run():
        async with http_host() as host:
            before = len(fake_azmcp.requests)
            with pytest.raises(HostError) as raised:
                await host.call("storage_account_create", {})
            assert raised.value.code == "tool_not_allowed" and len(fake_azmcp.requests) == before

    asyncio.run(run())
    # and before the host is even open
    assert code_of(http_host().call("storage_account_create", {})) == "tool_not_allowed"


def test_a_call_on_a_host_that_is_not_open_is_refused(http_host, fake_azmcp):
    host = http_host()
    assert code_of(host.call("group_list", {})) == "not_open"
    assert code_of(host.list_tools()) == "not_open"
    assert fake_azmcp.requests == []


@pytest.mark.parametrize("version", ["4.0.0-beta.1", "2.9.9", "", "30.0.0"])
def test_a_server_that_is_not_the_pinned_version_is_refused(http_host, fake_azmcp, version):
    fake_azmcp.version = version
    host = http_host()
    assert code_of(opened(host)) == "server_version"
    assert host._client is None and fake_azmcp.methods == ["initialize"]  # closed, and no tool was called


@pytest.mark.parametrize("step", ["garbage", "rpc-error"])
def test_a_server_that_does_not_identify_itself_is_refused(http_host, fake_azmcp, step):
    # It cannot be shown to be the pinned version, so it is treated as not being it.
    fake_azmcp.plan = [step]
    assert code_of(opened(http_host())) == "server_version"


def test_a_server_that_names_no_version_is_refused(http_host, fake_azmcp, monkeypatch):
    monkeypatch.setattr(fake_azmcp, "_result", lambda body: {"protocolVersion": "2025-11-25", "serverInfo": "x"})
    assert code_of(opened(http_host())) == "server_version"
    monkeypatch.setattr(fake_azmcp, "_result", lambda body: {"serverInfo": {"version": 3}})
    assert code_of(opened(http_host())) == "server_version"


def test_a_server_that_gives_no_name_still_opens(http_host, fake_azmcp, monkeypatch):
    real = fake_azmcp._result
    monkeypatch.setattr(
        fake_azmcp,
        "_result",
        lambda body: (
            {"protocolVersion": "2025-06-18", "serverInfo": {"version": "3.0.0"}}
            if body["method"] == "initialize"
            else real(body)
        ),
    )
    result = asyncio.run(one_call(http_host()))
    assert (result.server_name, result.server_version, result.protocol_version) == ("", "3.0.0", "2025-06-18")


# --------------------------------------------------------------------------------------- the host: each error code


def test_server_unreachable_when_nothing_answers(http_host, fake_azmcp):
    fake_azmcp.plan = ["refuse", "refuse"]
    host = http_host()
    assert code_of(opened(host)) == "server_unreachable"
    assert fake_azmcp.methods == ["initialize", "initialize"] and host._client is None


@pytest.mark.parametrize("status", [404, 500, 502, 503, 504, 302])
def test_server_unreachable_when_something_else_answers(http_host, fake_azmcp, status):
    # A gateway error, a wrong path or a redirect: something answered, but not the Azure MCP Server. Not tried again,
    # and a redirect is never followed (the token would go to another address).
    fake_azmcp.plan = [status]
    assert code_of(opened(http_host())) == "server_unreachable"
    assert fake_azmcp.methods == ["initialize"] and http_host.sleeps == []


def test_server_timeout_when_the_server_does_not_answer_in_time(http_host, fake_azmcp):
    fake_azmcp.plan = ["timeout"]
    assert code_of(opened(http_host())) == "server_timeout"
    assert fake_azmcp.methods == ["initialize"] and http_host.sleeps == []  # a timeout is not tried again


def test_server_auth_when_the_server_refuses_the_token_twice(http_host, fake_azmcp, fake_identity):
    fake_azmcp.accept = {"a-token-nobody-holds"}
    assert code_of(opened(http_host())) == "server_auth"
    assert fake_azmcp.methods == ["initialize", "initialize"]
    assert len(fake_identity.requests) == 2  # the first token, then one fresh one


def test_server_auth_when_the_identity_lacks_the_role(http_host, fake_azmcp, fake_identity):
    fake_azmcp.plan = [403]
    assert code_of(opened(http_host())) == "server_auth"
    assert fake_azmcp.methods == ["initialize"] and len(fake_identity.requests) == 1  # 403 is not tried again


def test_server_auth_without_sign_in_is_not_tried_again(http_host, fake_azmcp):
    fake_azmcp.plan = [401]
    assert code_of(opened(http_host(auth="none", url="http://127.0.0.1:5008/"))) == "server_auth"
    assert fake_azmcp.methods == ["initialize"]


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"IDENTITY_ENDPOINT": "http://127.0.0.1:1/msi/token"},
        {"IDENTITY_HEADER": FAKE_IDENTITY_HEADER},
        {"IDENTITY_ENDPOINT": "http://127.0.0.1:1/msi/token", "IDENTITY_HEADER": "  "},
        {"IDENTITY_ENDPOINT": "127.0.0.1:1/msi/token", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER},
        {"IDENTITY_ENDPOINT": "file:///etc/hostname", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER},
        {"IDENTITY_ENDPOINT": "http://someone@127.0.0.1:1/msi/token", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER},
        {"IDENTITY_ENDPOINT": "http://[::1/msi/token", "IDENTITY_HEADER": FAKE_IDENTITY_HEADER},
    ],
)
def test_identity_unavailable_without_a_usable_endpoint_sends_nothing_anywhere(
    http_host, fake_azmcp, fake_identity, env
):
    host = http_host(env=env)
    assert code_of(opened(host)) == "identity_unavailable"
    assert fake_azmcp.requests == [] and fake_identity.requests == [] and host._client is None


@pytest.mark.parametrize("step", [400, 403, 500, "refuse", "garbage"])
def test_identity_unavailable_when_the_endpoint_gives_no_token(http_host, fake_azmcp, fake_identity, step):
    fake_identity.plan = [step]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert fake_azmcp.requests == []  # no token, so nothing was sent to the server
    assert len(fake_identity.requests) == 1  # asked once: the identity endpoint is not tried again


@pytest.mark.parametrize("token", ["", "two words", "line\nbreak", "x" * 16_385, 7, None])
def test_identity_unavailable_when_the_token_is_not_usable_in_a_header(http_host, fake_azmcp, fake_identity, token):
    fake_identity.tokens = [token]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert fake_azmcp.requests == []


def test_identity_unavailable_when_the_answer_is_not_an_object_or_is_too_large(http_host, fake_identity, monkeypatch):
    monkeypatch.setattr(fake_identity, "handle", lambda request: httpx2.Response(200, json=["not", "an", "object"]))
    assert code_of(opened(http_host())) == "identity_unavailable"
    monkeypatch.setattr(
        fake_identity, "handle", lambda request: httpx2.Response(200, json={"access_token": "x", "pad": "y" * 70_000})
    )
    assert code_of(opened(http_host())) == "identity_unavailable"


def test_every_new_code_has_a_sentence_for_a_person():
    assert set(RUN_FAILURE_TEXT) == {
        "server_unreachable",
        "server_timeout",
        "server_auth",
        "identity_unavailable",
        "server_version",
        "overloaded",  # not one of ADR 0008's five: a second run that found the one connection in use
    }
    assert all("no evidence was written" in text for text in RUN_FAILURE_TEXT.values())


# ------------------------------------------------------------------------------------ the host: the two single retries


def test_opening_is_tried_once_more_after_one_second_when_nothing_answered(http_host, fake_azmcp):
    fake_azmcp.plan = ["refuse"]  # a replica that is restarting: the second try is answered
    result = asyncio.run(one_call(http_host()))
    assert fake_azmcp.methods == ["initialize", "initialize", "tools/call"] and result.is_error is False
    assert http_host.sleeps == [OPEN_RETRY_DELAY_SECONDS] == [1.0]


def test_opening_is_tried_once_more_after_a_dropped_connection_too(http_host, fake_azmcp):
    fake_azmcp.plan = ["drop"]
    asyncio.run(opened(http_host()))
    assert fake_azmcp.methods == ["initialize", "initialize"] and http_host.sleeps == [1.0]


def test_opening_is_tried_only_once_more(http_host, fake_azmcp):
    fake_azmcp.plan = ["refuse", "drop", "ok"]
    assert code_of(opened(http_host())) == "server_unreachable"
    assert fake_azmcp.methods == ["initialize", "initialize"] and http_host.sleeps == [1.0]


def test_a_401_is_answered_with_a_fresh_token_once(http_host, fake_azmcp, fake_identity):
    fake_azmcp.accept = {FAKE_TOKEN_2}  # the first token is refused, the fresh one is let in
    result = asyncio.run(one_call(http_host()))
    assert result.is_error is False
    assert fake_azmcp.methods == ["initialize", "initialize", "tools/call"]
    sent = [r["headers"]["authorization"] for r in fake_azmcp.requests]
    assert sent == [f"Bearer {FAKE_TOKEN}", f"Bearer {FAKE_TOKEN_2}", f"Bearer {FAKE_TOKEN_2}"]
    assert len(fake_identity.requests) == 2 and http_host.sleeps == []


def test_a_tool_call_answered_401_gets_one_fresh_token_and_is_sent_once_more(http_host, fake_azmcp, fake_identity):
    async def run():
        async with http_host() as host:
            fake_azmcp.accept = {FAKE_TOKEN_2}
            ok = await host.call("group_list", {"subscription": SUBSCRIPTION})
            fake_azmcp.accept = {"a-token-nobody-holds"}
            with pytest.raises(HostError) as raised:
                await host.call("group_list", {"subscription": SUBSCRIPTION})
            return ok, raised.value.code

    ok, code = asyncio.run(run())
    assert ok.is_error is False and code == "server_auth"
    assert fake_azmcp.methods == ["initialize"] + ["tools/call"] * 4
    assert len(fake_identity.requests) == 3


def test_a_fresh_token_that_cannot_be_had_is_identity_unavailable(http_host, fake_azmcp, fake_identity):
    fake_azmcp.accept = {"a-token-nobody-holds"}
    fake_identity.plan = ["ok", 500]
    assert code_of(opened(http_host())) == "identity_unavailable"
    assert fake_azmcp.methods == ["initialize"]


@pytest.mark.parametrize(
    ("step", "code"),
    [
        ("refuse", "server_unreachable"),
        ("drop", "server_unreachable"),
        ("timeout", "server_timeout"),
        (502, "server_unreachable"),
    ],
)
def test_a_tool_call_is_never_sent_twice(http_host, fake_azmcp, step, code):
    # Opening may be tried again; a tool call may not: the server may already have acted on it.
    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [step]
            with pytest.raises(HostError) as raised:
                await host.call("group_list", {"subscription": SUBSCRIPTION})
            # the connection is still usable for the next tool in the sequence
            after = await host.call("subscription_list", {})
            return raised.value.code, after

    got, after = asyncio.run(run())
    assert got == code and after.is_error is False
    assert fake_azmcp.methods == ["initialize", "tools/call", "tools/call"] and http_host.sleeps == []


@pytest.mark.parametrize("step", ["garbage", "rpc-error"])
def test_a_tool_call_answered_with_something_that_is_no_result_is_a_tool_error(http_host, fake_azmcp, step):
    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [step]
            await host.call("group_list", {"subscription": SUBSCRIPTION})

    assert code_of(run()) == "tool_error"


def test_an_error_result_is_carried_and_then_refused_by_evidence(http_host):
    result = asyncio.run(one_call(http_host(), "pricing_get", {"service": "x"}))
    assert result.is_error is True and result.text == "no such data"
    with pytest.raises(HostError, match="answered an error"):
        evidence_from_result(result, identity_mode=IdentityMode.MANAGED_IDENTITY, now=NOW)


def test_an_answer_larger_than_the_limit_is_not_read_into_memory(http_host, fake_azmcp, monkeypatch):
    monkeypatch.setattr("cloud_crawler_appliance.mcp_host.host.MAX_ANSWER_BYTES", 64)

    async def run():
        async with http_host():  # initialize is answered in more than 64 bytes
            pytest.fail("an oversized answer must not open the host")

    assert code_of(run()) == "server_version"


def test_answers_that_look_like_events_but_are_not_for_this_request(http_host, fake_azmcp, monkeypatch):
    def other_request(request):
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=': a comment\nevent: message\ndata: {"jsonrpc":"2.0","id":999,\ndata: "result":{}}\n\ndata: [1]\n\n',
        )

    monkeypatch.setattr(fake_azmcp, "handle", other_request)
    assert code_of(opened(http_host())) == "server_version"
    monkeypatch.setattr(
        fake_azmcp,
        "handle",
        lambda request: httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=b"data: \xff\n\n"),
    )
    assert code_of(opened(http_host())) == "server_version"


def test_tools_list_follows_pages_and_stops(http_host, fake_azmcp, monkeypatch):
    pages = iter([{"tools": [{"name": "a"}, "junk"], "nextCursor": "p2"}, {"tools": [{"name": "b"}]}])
    seen = []
    real = fake_azmcp._result

    def result(body):
        if body["method"] != "tools/list":
            return real(body)
        seen.append(body["params"])
        return next(pages)

    monkeypatch.setattr(fake_azmcp, "_result", result)

    async def run():
        async with http_host() as host:
            listed = await host.list_tools()
            fake_azmcp.plan = ["rpc-error"]
            with pytest.raises(HostError) as raised:
                await host.list_tools()
            return listed, raised.value.code

    listed, code = asyncio.run(run())
    assert [t["name"] for t in listed] == ["a", "b"] and seen == [{}, {"cursor": "p2"}] and code == "tool_error"


# ------------------------------------------------------------------------------------------------- the token request


def test_the_identity_request_has_exactly_the_documented_shape(http_host, fake_identity):
    # Microsoft Learn, "Managed identities in Azure Container Apps", REST endpoint reference: a GET to the address in
    # IDENTITY_ENDPOINT, the header X-IDENTITY-HEADER, and the query parameters resource, api-version and client_id.
    asyncio.run(opened(http_host()))
    [request] = fake_identity.requests
    assert request["method"] == "GET" and request["path"] == "/msi/token"
    assert request["url"].startswith("http://127.0.0.1:1/msi/token?")
    assert request["params"] == {
        "resource": FAKE_AUDIENCE,
        "api-version": "2019-08-01",
        "client_id": FAKE_IDENTITY_CLIENT_ID,
    }
    assert request["headers"]["x-identity-header"] == FAKE_IDENTITY_HEADER
    # nothing else of ours travels with it: no token, no cookie, and none of the other ways to name an identity
    assert not {"authorization", "cookie"} & set(request["headers"])
    assert set(request["headers"]) <= {
        "x-identity-header",
        "accept",
        "host",
        "user-agent",
        "accept-encoding",
        "connection",
    }


def test_a_token_is_kept_in_memory_until_shortly_before_it_expires(fake_identity, identity_env):
    now = [1_000_000.0]
    fake_identity.expires_on = str(1_000_000 + 3600)
    tokens = ManagedIdentityTokens(
        audience=FAKE_AUDIENCE,
        client_id=FAKE_IDENTITY_CLIENT_ID,
        env=identity_env,
        transport=httpx2.MockTransport(fake_identity.handle),
        clock=lambda: now[0],
    )

    async def run():
        first = await tokens.get()
        now[0] += 3600 - 300 - 1  # 300 written out: the margin itself is held by a test of its own
        again = await tokens.get()
        now[0] += 1  # inside the margin before expiry: asked again
        renewed = await tokens.get()
        forced = await tokens.get(fresh=True)
        return first, again, renewed, forced

    first, again, renewed, forced = asyncio.run(run())
    assert first == again == FAKE_TOKEN and renewed == FAKE_TOKEN_2 and forced == FAKE_TOKEN_2
    assert tokens.requests == 3 == len(fake_identity.requests)


@pytest.mark.parametrize("expires_on", ["soon", "", "12.5"])
def test_a_token_with_no_known_expiry_is_never_kept(fake_identity, identity_env, expires_on):
    fake_identity.expires_on = expires_on
    tokens = ManagedIdentityTokens(
        audience=FAKE_AUDIENCE,
        client_id=FAKE_IDENTITY_CLIENT_ID,
        env=identity_env,
        transport=httpx2.MockTransport(fake_identity.handle),
    )

    async def run():
        return await tokens.get(), await tokens.get()

    assert asyncio.run(run()) == (FAKE_TOKEN, FAKE_TOKEN_2) and tokens.requests == 2


def test_a_failed_request_forgets_the_token_it_held(fake_identity, identity_env):
    tokens = ManagedIdentityTokens(
        audience=FAKE_AUDIENCE,
        client_id=FAKE_IDENTITY_CLIENT_ID,
        env=identity_env,
        transport=httpx2.MockTransport(fake_identity.handle),
    )

    async def run():
        await tokens.get()
        fake_identity.plan = [500]
        with pytest.raises(HostError):
            await tokens.get(fresh=True)

    asyncio.run(run())
    assert tokens._token == "" and tokens._expires_at == 0.0


def test_the_token_source_reads_the_real_environment_when_given_none(monkeypatch, fake_identity):
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://127.0.0.1:1/msi/token")
    monkeypatch.setenv("IDENTITY_HEADER", FAKE_IDENTITY_HEADER)
    tokens = ManagedIdentityTokens(
        audience=FAKE_AUDIENCE, client_id=FAKE_IDENTITY_CLIENT_ID, transport=httpx2.MockTransport(fake_identity.handle)
    )
    assert asyncio.run(tokens.get()) == FAKE_TOKEN


# ------------------------------------------------------------------------------------------------- the collection run


def test_collect_over_http_ingests_every_result_as_a_managed_identity_observation(http_host, fake_azmcp):
    ledger = InMemoryLedger()

    async def run():
        async with http_host() as host:
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, actor_hash="sha256:abc", now=NOW)

    run = asyncio.run(run())
    assert (
        run.summary == {"evidence": 10, "rows": 24, "errors": 0} and run.identityMode is IdentityMode.MANAGED_IDENTITY
    )
    assert [s.tool for s in run.sources] == [
        *(tool for tool, _ in standard_sequence(SUBSCRIPTION, NOW)),
        "group_resource_list",
    ]
    assert all(tool in ALLOWED_TOOLS for tool in fake_azmcp.methods if tool not in {"initialize", "tools/call"})
    for record in ledger.evidence.values():
        assert record.kind.value == "azure-mcp-result" and record.evidenceClass.value == "observed"
        assert record.provenance.identityMode is IdentityMode.MANAGED_IDENTITY
        assert record.provenance.serverVersion == "3.0.0+fake" and record.provenance.serverName == "Azure MCP Server"
        # the request parameters are stored as hashes, never as text
        assert all(v.startswith("sha256:") for v in record.provenance.parametersRedacted.values())
        assert SUBSCRIPTION not in str(record.provenance.parametersRedacted)


def test_one_tool_failing_in_the_middle_is_recorded_by_code_and_the_run_goes_on(http_host, fake_azmcp):
    ledger = InMemoryLedger()

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = ["ok", "timeout", "refuse", 403]
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    failed = ["server_timeout", "server_unreachable", "server_auth"]
    # the groups were not read, so what is in them could not be asked: that is said too, without a call
    assert run.errors == [*failed, "tool_error"]
    assert [s.status for s in run.sources] == ["ok", *failed, *["ok"] * 5, "tool_error"]
    assert run.sources[-1].tool == "group_resource_list" and run.sources[-1].evidenceIds == []
    # exactly the six observations that were made are in the ledger; nothing stands in for the four that were not
    assert run.summary["evidence"] == 6 == len(ledger.evidence)
    assert sorted(e.provenance.tool for e in ledger.evidence.values()) == [
        *["advisor_recommendation_list"] * 4,
        "policy_assignment_list",
        "subscription_list",
    ]
    assert fake_azmcp.methods == ["initialize"] + ["tools/call"] * 9  # nine calls, none sent twice


def test_two_runs_on_one_host_take_turns(http_host, fake_azmcp):
    # The appliance holds one host. Two runs at once must not close each other's connection: the second waits.
    host = http_host()

    async def run():
        return await asyncio.gather(one_call(host), one_call(host, "subscription_list", {}))

    first, second = asyncio.run(run())
    assert first.is_error is False and second.is_error is False
    assert fake_azmcp.methods == ["initialize", "tools/call", "initialize", "tools/call"]


def test_a_failure_that_is_not_the_hosts_own_still_closes_and_frees_the_host(fake_azmcp):
    async def interrupted(seconds: float) -> None:
        raise RuntimeError("interrupted while waiting")

    host = HttpAzureMcpHost(
        URL, auth="none", tokens=None, transport=httpx2.MockTransport(fake_azmcp.handle), sleep=interrupted
    )
    fake_azmcp.plan = ["refuse"]
    with pytest.raises(RuntimeError, match="interrupted"):
        asyncio.run(opened(host))
    assert host._client is None and not host._busy.locked()
    assert asyncio.run(one_call(host)).is_error is False  # usable again


def test_tools_list_stops_at_one_hundred_pages(http_host, fake_azmcp, monkeypatch):
    real = fake_azmcp._result
    monkeypatch.setattr(
        fake_azmcp,
        "_result",
        lambda body: (
            {"tools": [{"name": "a"}], "nextCursor": "again"} if body["method"] == "tools/list" else real(body)
        ),
    )

    async def run():
        async with http_host() as host:
            return await host.list_tools()

    assert len(asyncio.run(run())) == 100 and fake_azmcp.methods.count("tools/list") == 100


# ------------------------------------------------------------------------------- how a hosted server is started


def test_the_hosted_arguments_are_the_ones_the_decision_record_lists():
    # ADR 0008, decision 1.4, in that order. The HTTP contract test starts the pinned package with exactly these.
    args = http_server_args()
    assert args[:10] == [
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
    assert args[10:] == [part for namespace in NAMESPACES for part in ("--namespace", namespace)]
    assert not [arg for arg in args if arg.startswith("--dangerously")]
    assert all(switch.startswith("--dangerously") for switch in NEVER_PASSED_WHEN_HOSTED)


# ------------------------------------------------------------------------------------------- the documents keep up


def test_every_hosted_setting_and_error_code_is_written_down_where_a_person_looks():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    settings = [
        "CC_AZMCP_URL",
        "CC_AZMCP_AUTH",
        "CC_AZMCP_AUDIENCE",
        "CC_AZMCP_IDENTITY_CLIENT_ID",
        "CC_AZMCP_CONNECT_TIMEOUT_SECONDS",
        "CC_AZMCP_READ_TIMEOUT_SECONDS",
    ]
    # The guide pages (Configuration, Troubleshooting, Known limitations, Operations) moved to the HCW documentation
    # site on 2026-12-20 (https://docs.hybridcloudworks.com/apps/cloud-crawler/), written in the website repository,
    # so this test reads only the files that stay here. A change that makes a site page wrong updates it in a website
    # pull request (CLAUDE.md, "Documentation model").
    for name in (".env.example", "README.md"):
        text = (root / name).read_text(encoding="utf-8")
        assert [s for s in settings if s not in text] == [], name
    text = (root / "README.md").read_text(encoding="utf-8")
    assert [code for code in RUN_FAILURE_TEXT if f"`{code}`" not in text] == [], "README.md"
    assert "http-managed-identity" in text, "README.md"
    # what has not been run is said wherever the hosted mode is described
    for name in ("README.md", "VALIDATION.md"):
        text = " ".join((root / name).read_text(encoding="utf-8").split())
        assert "real managed identity" in text, name
