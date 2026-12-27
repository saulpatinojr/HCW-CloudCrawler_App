"""The rules that already hold keep holding for the hosted Azure MCP connection (ADR 0008, decision 3.7).

Content-free logs (every event through the guard; no address, audience, token, identity header, argument or result in
a log line or an error message), redaction at ingest with the raw hash taken first, `meta.callsAzure`, no cloud SDK
and no stored credential. Everything runs against the in-process fakes in `tests/hosted_fakes.py`."""

from __future__ import annotations

import asyncio
import json
import re
import traceback
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cloud_crawler_core.hashing import sha256_of
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import IdentityMode
from cloud_crawler_core.redaction import ALLOWED_WORDS, VisitorDataError
from hosted_fakes import FAKE_AUDIENCE, FAKE_IDENTITY_CLIENT_ID, FAKE_IDENTITY_HEADER, FAKE_TOKEN, FAKE_TOKEN_2
from mcp.client import Client

from cloud_crawler_appliance.edition import FORBIDDEN_ENV, EditionError, refuse_forbidden_env
from cloud_crawler_appliance.mcp_host import HostError, collect
from cloud_crawler_appliance.mcp_host import host as host_module
from cloud_crawler_appliance.mcp_host.host import evidence_from_result
from cloud_crawler_appliance.mcp_server import build_mcp_server
from cloud_crawler_appliance.security import logging as logs

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "cloud_crawler_appliance"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ACTOR = "00000000-0000-0000-0000-000000000011"
NOW = datetime(2026, 10, 21, 12, 0, tzinfo=UTC)
# Nothing of these may appear in a log line or an error: the tokens, the identity header, the server's address, the
# audience, the identity's client id, the subscription asked about, and what the fake server says when it refuses.
PRIVATE = (
    FAKE_TOKEN,
    FAKE_TOKEN_2,
    FAKE_IDENTITY_HEADER,
    "example.test",
    "127.0.0.1",
    "msi/token",
    FAKE_AUDIENCE,
    FAKE_IDENTITY_CLIENT_ID,
    SUBSCRIPTION,
    "do not repeat me",
    "rg-hcw-sample",
    "Bearer",
)
# Every failure the fakes can script, as (what the server does, what the identity endpoint does).
FAILURES = [
    (["refuse", "refuse"], []),
    (["drop", "drop"], []),
    (["timeout"], []),
    ([401, 401], []),
    ([403], []),
    ([502], []),
    (["garbage"], []),
    (["rpc-error"], []),
    ([], [500]),
    ([], ["refuse"]),
    ([], ["garbage"]),
    ([401], ["ok", 403]),
]


@pytest.fixture
def loud():
    logs.configure(silent=False)
    yield
    logs.configure(silent=False)


def lines_of(capsys) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.strip()]


def assert_private(text: str) -> None:
    for value in PRIVATE:
        assert value not in text, f"{value!r} leaked"


# ------------------------------------------------------------------------------------------------------------- logs


def test_a_hosted_run_logs_codes_counts_and_durations_only(http_host, fake_azmcp, loud, capsys, monkeypatch):
    guarded = []
    real_guard = logs.assert_no_visitor_data
    monkeypatch.setattr(logs, "assert_no_visitor_data", lambda event: (guarded.append(dict(event)), real_guard(event)))

    async def run():
        async with http_host() as host:
            fake_azmcp.plan = ["ok", "timeout"]
            return await collect(host, InMemoryLedger(), subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    raw = capsys.readouterr().err
    assert_private(raw)
    lines = [json.loads(line) for line in raw.splitlines()]
    assert len(lines) == 10 == len(guarded)  # one for opening, one for each of the nine calls, each through the guard
    assert lines[0] == {"ts": lines[0]["ts"], "event": "azure_mcp_call", "status": "ok", "ms": lines[0]["ms"]} | {
        "opened": True,
        "attempts": 1,
    }
    assert [(line.get("tool"), line["status"]) for line in lines[1:]] == [
        ("subscription_list", "ok"),
        ("group_list", "server_timeout"),
        *[("advisor_recommendation_list", "ok")] * 6,
        ("policy_assignment_list", "ok"),
    ]
    for line in lines:
        assert set(line) <= {"ts", "event", "status", "ms", "opened", "attempts", "tool"}
        assert isinstance(line["ms"], int) and line["event"] == "azure_mcp_call"
    assert run.errors == ["server_timeout", "tool_error"]  # no groups, so nothing to ask what is in them


@pytest.mark.parametrize(("server", "identity"), FAILURES)
def test_no_failure_puts_anything_private_in_a_log_line_or_an_error(
    http_host, fake_azmcp, fake_identity, loud, capsys, server, identity
):
    fake_azmcp.plan, fake_identity.plan = list(server), list(identity)

    async def run():
        async with http_host() as host:
            await host.call("group_list", {"subscription": SUBSCRIPTION})

    with pytest.raises(HostError) as raised:
        asyncio.run(run())
    error = raised.value
    lines = lines_of(capsys)
    assert_private(json.dumps(lines))
    assert lines[-1]["status"] == error.code and lines[-1]["event"] == "azure_mcp_call"
    # the error itself: its text, how it prints, and the traceback a careless caller might write somewhere
    assert_private(str(error) + repr(error) + "".join(traceback.format_exception(error)))
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__ is True)


@pytest.mark.parametrize("step", ["refuse", "timeout", 401, 403, 502, "garbage"])
def test_a_failed_tool_call_logs_the_tool_and_the_code_and_nothing_else(http_host, fake_azmcp, loud, capsys, step):
    async def run():
        async with http_host() as host:
            fake_azmcp.plan = [step, 401]  # a 401 is tried once more, so the second answer is scripted too
            with pytest.raises(HostError) as raised:
                await host.call("group_list", {"subscription": SUBSCRIPTION})
            return raised.value

    error = asyncio.run(run())
    lines = lines_of(capsys)
    assert lines[-1]["tool"] == "group_list" and lines[-1]["status"] == error.code
    assert_private(json.dumps(lines) + str(error) + "".join(traceback.format_exception(error)))


def test_the_new_words_are_a_closed_set_and_nothing_else_gets_past_the_guard(loud, capsys):
    assert {w.value for w in logs.Word} == {
        "http",
        "server_unreachable",
        "server_timeout",
        "server_auth",
        "identity_unavailable",
        "records_loaded",
        "records_saved",
        "records_unreadable",
        "records_unavailable",
        "records_conflict",
        "records_too_large",
        "scheduled_read",
    }
    # none of them shadows a word the engine already allows, and `server_version` is the engine's own
    assert not {w.value for w in logs.Word} & ALLOWED_WORDS and "server_version" in ALLOWED_WORDS
    assert logs.word("http") is logs.Word.HTTP and logs.word("server_version") == "server_version"
    assert logs.word("stdio") == "stdio" and logs.word(7) == 7 and logs.word(None) is None
    logs.log_event("startup", azmcp=logs.word("http"), status=logs.word("server_auth"))
    [line] = lines_of(capsys)
    assert line["azmcp"] == "http" and line["status"] == "server_auth"
    for text in (FAKE_TOKEN, "https://hcw-sample-azmcp.example.test/", "HTTP", "server_unreachable ", "http2"):
        assert logs.word(text) == text  # passed on unchanged, so the guard refuses it as it always did
        with pytest.raises(VisitorDataError):
            logs.log_event("startup", azmcp=logs.word(text))
    assert capsys.readouterr().err == ""


def test_the_http_library_cannot_write_its_own_log_lines(http_host, loud, capsys, caplog):
    import logging

    assert {"httpx2", "httpcore2"} <= set(logs.QUIET_LOGGERS)

    async def run():
        async with http_host() as host:
            await host.call("group_list", {"subscription": SUBSCRIPTION})

    with caplog.at_level(logging.DEBUG):
        asyncio.run(run())
    assert_private(caplog.text + capsys.readouterr().err)
    for name in ("httpx2", "httpcore2"):
        assert logging.getLogger(name).propagate is False and not logging.getLogger(name).isEnabledFor(logging.CRITICAL)


# -------------------------------------------------------------------------------- the appliance's answer to a person


@pytest.mark.parametrize(
    ("server", "identity", "code"),
    [
        (["refuse", "refuse"], [], "server_unreachable"),
        (["timeout"], [], "server_timeout"),
        ([401, 401], [], "server_auth"),
        ([403], [], "server_auth"),
        ([], [500], "identity_unavailable"),
    ],
)
def test_a_run_that_cannot_start_answers_the_code_and_writes_nothing(
    http_host, fake_azmcp, fake_identity, loud, capsys, server, identity, code
):
    fake_azmcp.plan, fake_identity.plan = list(server), list(identity)
    ledger = InMemoryLedger()

    async def run():
        async with Client(build_mcp_server(ledger, host=http_host())) as client:
            answer = await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})
            listed = await client.call_tool("evidence_list", {})
            return answer, listed

    answer, listed = asyncio.run(run())
    assert answer.is_error is True and answer.structured_content is None
    text = "".join(getattr(item, "text", "") for item in answer.content)
    assert f"{code}: " in text and "no evidence was written" in text
    assert_private(text)
    # nothing was written and nothing was invented: no evidence, no proposal, no contradiction
    assert listed.structured_content["total"] == 0 and len(ledger.evidence) == 0
    assert ledger.open_proposals() == [] and ledger.open_contradictions() == []
    assert "tools/call" not in fake_azmcp.methods
    lines = lines_of(capsys)
    assert lines[-1] == {"ts": lines[-1]["ts"], "event": "collection_run", "status": code}
    assert_private(json.dumps(lines))


def test_a_wrong_server_version_answers_the_code_and_writes_nothing(http_host, fake_azmcp, loud, capsys):
    fake_azmcp.version = "4.0.0-beta.1"
    ledger = InMemoryLedger()

    async def run():
        async with Client(build_mcp_server(ledger, host=http_host())) as client:
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    answer = asyncio.run(run())
    text = "".join(getattr(item, "text", "") for item in answer.content)
    assert answer.is_error is True and "server_version: " in text and "3.0.0" in text
    assert len(ledger.evidence) == 0 and lines_of(capsys)[-1]["status"] == "server_version"


def test_calls_azure_is_true_for_the_collection_tool_only(http_host, loud):
    async def run():
        async with Client(build_mcp_server(InMemoryLedger(), host=http_host())) as client:
            return {tool.name: tool.meta for tool in (await client.list_tools()).tools}

    meta = asyncio.run(run())
    assert meta["collection_run_azure"]["callsAzure"] is True
    assert all(m["callsAzure"] is False for name, m in meta.items() if name != "collection_run_azure") and len(meta) > 5


def test_a_successful_hosted_run_logs_the_mode_as_a_fixed_word(http_host, loud, capsys):
    ledger = InMemoryLedger()

    async def run():
        async with Client(build_mcp_server(ledger, host=http_host())) as client:
            return await client.call_tool("collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR})

    answer = asyncio.run(run())
    assert answer.is_error is False and answer.structured_content["azureConnectivity"] == "http"
    assert answer.structured_content["run"]["identityMode"] == "managed-identity"
    assert answer.structured_content["run"]["summary"] == {"evidence": 10, "rows": 24, "errors": 0}
    raw = capsys.readouterr().err
    assert_private(raw)  # the calls that name a resource group included
    lines = [json.loads(line) for line in raw.splitlines()]
    assert [line.get("tool") for line in lines].count("group_resource_list") == 2
    last = lines[-1]
    assert (last["event"], last["mode"], last["evidence"], last["errors"]) == ("collection_run", "http", 10, 0)
    assert ACTOR not in str(answer.content) and len(ledger.evidence) == 10


# ----------------------------------------------------------------------------- redaction, and the hash taken before it


def test_a_result_is_hashed_as_it_arrived_and_redacted_before_it_is_stored(http_host, fake_azmcp):
    arrived = {
        "groups": [
            {
                "name": "rg-hcw-sample-prod",
                "id": f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-hcw-sample-prod",
                "location": "centralus",
                "password": "hcw-sample-not-a-real-password",
                "tags": {"apiKey": "hcw-sample-not-a-real-key"},
            }
        ]
    }
    fake_azmcp.extra_results["group_list"] = {"content": [], "structuredContent": arrived, "isError": False}

    async def run():
        async with http_host() as host:
            result = await host.call("group_list", {"subscription": SUBSCRIPTION})
            return result, evidence_from_result(result, identity_mode=host.identity_mode, now=NOW)

    result, record = asyncio.run(run())
    assert result.structured == arrived  # the host hands over what arrived, untouched
    assert record.payloadHash == sha256_of(arrived)  # the hash proves what arrived: taken before redaction
    stored = json.dumps(record.model_dump(mode="json"))
    assert "hcw-sample-not-a-real-password" not in stored and "hcw-sample-not-a-real-key" not in stored
    assert record.redaction.removedCount == 2
    assert record.provenance.identityMode is IdentityMode.MANAGED_IDENTITY and record.provenance.tool == "group_list"


# --------------------------------------------------------------------------------------- no SDK, no stored credential


def test_the_hosted_connection_uses_no_cloud_sdk_and_no_credential_class():
    # The class names are put together here so that this file does not itself contain one (test_no_secrets reads it).
    credential_classes = [
        f"{kind}Credential" for kind in ("ManagedIdentity", "DefaultAzure", "AzureCli", "Environment")
    ]
    forbidden = re.compile(
        r"^\s*(?:from|import)\s+(azure|msal|msrest|adal|boto3|botocore|google\.cloud)\b|"
        + "|".join(credential_classes),
        re.MULTILINE,
    )
    for path in sorted(SRC.rglob("*.py")):
        assert not forbidden.search(path.read_text(encoding="utf-8")), path.name
    # the two modules of the hosted connection import one HTTP client and nothing that talks to a cloud
    identity = (SRC / "mcp_host" / "identity.py").read_text(encoding="utf-8")
    imported = set(re.findall(r"^(?:from|import)\s+([\w.]+)", identity, re.MULTILINE))
    assert imported == {
        "__future__",
        "asyncio",
        "json",
        "os",
        "time",
        "collections.abc",
        "urllib.parse",
        "httpx2",
        "cloud_crawler_appliance.mcp_host.errors",
    }


def test_the_token_is_held_in_memory_only(http_host, fake_azmcp, tmp_path, monkeypatch):
    # The run happens in an empty folder; afterwards the folder is still empty and the ledger holds no token.
    monkeypatch.chdir(tmp_path)
    ledger = InMemoryLedger()

    async def run():
        async with http_host() as host:
            return await collect(host, ledger, subscription_id=SUBSCRIPTION, now=NOW)

    run = asyncio.run(run())
    assert list(tmp_path.iterdir()) == []
    kept = run.model_dump_json() + "".join(e.model_dump_json() for e in ledger.evidence.values())
    for value in (FAKE_TOKEN, FAKE_IDENTITY_HEADER, FAKE_AUDIENCE, FAKE_IDENTITY_CLIENT_ID, "example.test"):
        assert value not in kept


def test_the_start_up_refusals_are_the_same_five_and_do_not_depend_on_the_mode():
    assert FORBIDDEN_ENV == (
        "AZURE_CLIENT_SECRET",
        "AZURE_CLIENT_CERTIFICATE_PATH",
        "AZURE_CLIENT_CERTIFICATE_PASSWORD",
        "AZURE_USERNAME",
        "AZURE_PASSWORD",
    )
    hosted = {
        "CC_AZMCP_MODE": "http",
        "IDENTITY_ENDPOINT": "http://127.0.0.1:1/msi/token",
        "IDENTITY_HEADER": FAKE_IDENTITY_HEADER,
    }
    refuse_forbidden_env(hosted)  # what Azure hands a container with a managed identity is not refused
    for name in FORBIDDEN_ENV:
        with pytest.raises(EditionError):
            refuse_forbidden_env({**hosted, name: "value"})


def test_the_host_module_keeps_one_place_that_adds_the_token_to_a_request():
    source = Path(host_module.__file__).read_text(encoding="utf-8")
    assert source.count("Authorization") == 1 and source.count("Bearer") == 1
