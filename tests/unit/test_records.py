"""The kept records (records.py): the file, the blob in Azure Storage (a fake one, no socket), and the rule that
nothing kept is ever lost silently: not at a start that cannot read it, not at a save that fails, and not when two
copies of the appliance write at once."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import (
    DecisionRecord,
    EvidenceClass,
    EvidenceKind,
    ScopeKind,
    SourceProvenance,
    SourceType,
    Subject,
)
from fastapi.testclient import TestClient
from hosted_fakes import FAKE_IDENTITY_CLIENT_ID, FAKE_TOKEN, FAKE_TOKEN_2
from mcp.client import Client
from mcp.server.mcpserver.exceptions import ToolError

from cloud_crawler_appliance import records as module
from cloud_crawler_appliance.api import create_app
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens
from cloud_crawler_appliance.mcp_server import build_mcp_server, evaluate
from cloud_crawler_appliance.records import BlobRecords, FileRecords, Records, RecordsError, store_for
from cloud_crawler_appliance.security import logging as logs

URL = "https://hcwsamplest01.blob.core.windows.net/records/ledger.json"
TABLES = ("decisions", "evidence", "findings", "contradictions", "proposals", "approvals", "evaluations")


def merged(*sides: dict) -> tuple[dict, int]:
    """`records.merged` for what a test names; the other tables are empty."""
    result, overruled = module.merged(*({**{name: {} for name in TABLES}, **side} for side in sides))
    return {name: table for name, table in result.items() if table or name in sides[0]}, overruled


ACTOR = "00000000-0000-0000-0000-000000000012"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"


@pytest.fixture(autouse=True)
def loud_logs():
    logs.configure(silent=False)


class FakeBlob:
    """One blob, as Azure Storage answers for it: ETags, `If-Match` and `If-None-Match` (Microsoft Learn, "Specifying
    conditional headers for Blob service operations"). `plan` scripts the next answers: a status, `"refuse"`, or
    `"lost"` (it is written, and the answer never arrives)."""

    def __init__(self, content: bytes | None = None) -> None:
        self.content = content
        self.version = 1
        self.plan: list[object] = []
        self.requests: list[httpx2.Request] = []
        self.missing = "BlobNotFound"

    @property
    def etag(self) -> str:
        return f'"0x{self.version}"'

    def put(self, content: bytes) -> None:
        self.content, self.version = content, self.version + 1

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        step = self.plan.pop(0) if self.plan else "ok"
        if step == "refuse":
            raise httpx2.ConnectError("no address here", request=request)
        if isinstance(step, int):
            return httpx2.Response(step, headers={"location": "https://hcw-sample.example.test/"}, text="do not repeat")
        if request.method == "GET":
            if self.content is None:
                return httpx2.Response(404, headers={"x-ms-error-code": self.missing})
            return httpx2.Response(200, headers={"etag": self.etag}, content=self.content)
        only_if, only_new = request.headers.get("if-match"), request.headers.get("if-none-match")
        assert (only_if is None) != (only_new is None), "a write always says what it replaces"
        if (only_new == "*" and self.content is not None) or (
            only_if and (self.content is None or only_if != self.etag)
        ):
            return httpx2.Response(409 if only_new else 412)
        self.put(request.read())
        if step == "lost":
            raise httpx2.ReadError("gone", request=request)
        return httpx2.Response(201, headers={"etag": self.etag})


@pytest.fixture
def blob() -> FakeBlob:
    return FakeBlob()


@pytest.fixture
def blob_store(blob, fake_identity, identity_env):
    def make() -> BlobRecords:
        tokens = ManagedIdentityTokens(
            audience=module.STORAGE_AUDIENCE,
            client_id=FAKE_IDENTITY_CLIENT_ID,
            env=identity_env,
            transport=httpx2.MockTransport(fake_identity.handle),
        )
        return BlobRecords(URL, tokens, transport=httpx2.MockTransport(blob.handle))

    return make


@pytest.fixture
def decision(made_decision, sample_decision):
    def make(title: str = "one") -> DecisionRecord:
        return made_decision(sample_decision, title=title)

    return make


async def no_wait(_: float) -> None:
    pass


def titles(content: bytes | None) -> set[str]:
    return {d["title"] for d in json.loads(content or b"{}")["decisions"].values()}


def add_export(ledger: InMemoryLedger, payload: dict) -> str:
    record = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
    )
    return ledger.add_evidence(record).evidenceId


async def started(store) -> tuple[InMemoryLedger, Records]:
    ledger = InMemoryLedger()
    records = Records(ledger, store, sleep=no_wait)
    await records.load()
    return ledger, records


# ------------------------------------------------------------------------------------------------------- a restart


@pytest.fixture(params=["file", "azure-storage"])
def places(request, tmp_path, blob_store):
    """`store()` is one more run of the appliance on the same place."""
    return (lambda: FileRecords(str(tmp_path / "records.json"))) if request.param == "file" else blob_store


def test_a_restart_keeps_decisions_and_answers(places, recordings_dir, observations_decision):
    env = {"CC_LOG_SILENT": "1", "CC_AZMCP_MODE": "recorded", "CC_AZMCP_RECORDINGS": str(recordings_dir)}

    def tool(client: TestClient, name: str, **arguments) -> dict:
        answer = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
            headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"},
        )
        text = answer.text
        body = json.loads(text.split("data: ", 1)[1].splitlines()[0]) if "data: " in text else answer.json()
        assert not body["result"].get("isError"), body
        return body["result"]["structuredContent"]

    with TestClient(create_app(env=env, store=places()), base_url="http://127.0.0.1:8080") as client:
        made = tool(client, "adr_create", decision=observations_decision)["decisionId"]
        tool(client, "adr_accept", decisionId=made, actorId=ACTOR)
        tool(client, "collection_run_azure", subscriptionId=SUBSCRIPTION, actorId=ACTOR)
        tool(client, "drift_evaluate", decisionId=made)
        [review, *_] = tool(client, "review_list")["proposals"]
        tool(client, "review_decide", proposalId=review["proposalId"], decision="reject", actorId=ACTOR)
        before = client.get("/api/health").json()["ledger"]
        assert before["evidence"] > 0 and before["saveFailed"] is False and before["kept"] in ("file", "azure-storage")
    with TestClient(create_app(env=env, store=places()), base_url="http://127.0.0.1:8080") as client:
        assert client.get("/api/health").json()["ledger"] == before
        assert tool(client, "adr_get", decisionId=made)["status"] == "accepted"
        assert review["proposalId"] in {
            p["proposalId"] for p in tool(client, "review_list", status="rejected")["proposals"]
        }


def test_only_a_tool_that_changes_something_saves(tmp_path, sample_decision):
    path = tmp_path / "records.json"

    async def run() -> None:
        ledger, records = await started(FileRecords(str(path)))
        async with Client(build_mcp_server(ledger, records=records)) as client:
            await client.call_tool("adr_list", {})
            assert not path.exists(), "reading saves nothing, and an empty ledger is not written for it"
            await client.call_tool("adr_create", {"decision": sample_decision})
            written = path.stat().st_mtime_ns, path.read_bytes()
            assert len(titles(written[1])) == 1
            await client.call_tool("adr_list", {})
            await records.save()
            assert (path.stat().st_mtime_ns, path.read_bytes()) == written, "nothing changed, so nothing is written"

    asyncio.run(run())


# ------------------------------------------------------------------------------------------- what cannot be read


@pytest.mark.parametrize(
    "content", [b"", b"{", b"\xff\xfe", b"[]", b'{"schemaVersion":"999"}', b"[" * 200_000], ids=range(6)
)
def test_records_that_cannot_be_read_stop_the_start_and_stay_as_they_are(tmp_path, content, capsys):
    path = tmp_path / "records.json"
    path.write_bytes(content)
    app = create_app(env={"CC_RECORDS_FILE": str(path)})
    with pytest.raises(RecordsError) as raised, TestClient(app):
        pytest.fail("the appliance must not start")
    assert raised.value.code == "records_unreadable" and path.read_bytes() == content
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert lines[-1]["event"] == "startup_refused" and lines[-1]["status"] == "records_unreadable"
    assert "records.json" not in json.dumps(lines) + str(raised.value)
    assert [p.name for p in tmp_path.iterdir()] == ["records.json"]


def test_a_folder_that_is_not_there_or_a_file_that_is_too_large_stops_the_start(tmp_path, monkeypatch):
    async def code(path: Path) -> str:
        with pytest.raises(RecordsError) as raised:
            await started(FileRecords(str(path)))
        return raised.value.code

    assert asyncio.run(code(tmp_path / "nowhere" / "records.json")) == "records_unavailable"
    folder = tmp_path / "folder.json"
    folder.mkdir()
    assert asyncio.run(code(folder)) == "records_unavailable"
    monkeypatch.setattr(module, "MAX_RECORDS_BYTES", 3)
    (tmp_path / "records.json").write_bytes(b"four")
    assert asyncio.run(code(tmp_path / "records.json")) == "records_too_large"


def test_storage_that_is_not_ready_yet_is_asked_again(blob, blob_store, fake_identity):
    blob.plan = ["refuse", 403, 503]
    fake_identity.plan = [500]

    async def run():
        waits = []

        async def wait(seconds: float) -> None:
            waits.append(seconds)

        records = Records(InMemoryLedger(), blob_store(), sleep=wait)
        await records.load()
        return waits

    assert len(asyncio.run(run())) == 4


@pytest.mark.parametrize(
    ("answer", "code"),
    [(403, "records_unavailable"), (302, "records_unavailable"), ("refuse", "records_unavailable")],
)
def test_storage_that_never_lets_the_appliance_in_stops_the_start(blob, blob_store, monkeypatch, answer, code):
    monkeypatch.setattr(module, "START_SECONDS", -1)
    blob.plan = [answer]
    with pytest.raises(RecordsError) as raised:
        asyncio.run(started(blob_store()))
    assert raised.value.code == code and "hcwsamplest01" not in str(raised.value)
    assert len(blob.requests) == 1, "a redirect is not followed: it would be handed the token"


def test_a_missing_container_is_not_a_first_start(blob, blob_store, monkeypatch):
    monkeypatch.setattr(module, "START_SECONDS", -1)
    blob.missing = "ContainerNotFound"
    with pytest.raises(RecordsError) as raised:
        asyncio.run(started(blob_store()))
    assert raised.value.code == "records_unavailable"


def test_an_answer_larger_than_the_limit_is_not_read_to_its_end(blob, blob_store, monkeypatch):
    monkeypatch.setattr(module, "MAX_RECORDS_BYTES", 3)
    blob.content = b"four"
    with pytest.raises(RecordsError) as raised:
        asyncio.run(started(blob_store()))
    assert raised.value.code == "records_too_large" and len(blob.requests) == 1, "asking again would not help"


# ------------------------------------------------------------------------------------------- what storage is sent


def test_the_request_carries_a_storage_token_and_what_it_replaces(blob, blob_store, fake_identity, decision):
    blob.plan = ["ok", 401]

    async def run() -> None:
        ledger, records = await started(blob_store())
        ledger.add_decision(decision("one"))
        await records.save()
        ledger.add_decision(decision("two"))
        await records.save()
        assert not records.save_failed

    asyncio.run(run())
    assert fake_identity.requests[0]["params"]["resource"] == "https://storage.azure.com/"
    assert fake_identity.requests[0]["params"]["client_id"] == FAKE_IDENTITY_CLIENT_ID
    first, refused, retried, second = blob.requests
    assert {str(r.url) for r in blob.requests} == {URL}
    assert first.method == "GET" and first.headers["authorization"] == f"Bearer {FAKE_TOKEN}"
    assert refused.headers["authorization"] == f"Bearer {FAKE_TOKEN}"
    assert retried.headers["authorization"] == f"Bearer {FAKE_TOKEN_2}", "a refused token is replaced once"
    assert retried.headers["if-none-match"] == "*" and "if-match" not in retried.headers
    assert second.headers["if-match"] == '"0x2"' and second.headers["x-ms-blob-type"] == "BlockBlob"
    assert titles(blob.content) == {"one", "two"}


# --------------------------------------------------------------------------------------------- a save that fails


def test_a_failed_save_is_shown_keeps_the_change_and_is_made_up_for(blob, blob_store, sample_decision, capsys):
    store = blob_store()
    app = create_app(env={}, store=store)
    with TestClient(app, base_url="http://127.0.0.1:8080") as client:
        blob.plan = [503]

        def create(title: str) -> dict:
            answer = client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "adr_create", "arguments": {"decision": {**sample_decision, "title": title}}},
                },
                headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"},
            )
            assert answer.status_code == 200 and '"isError":true' not in answer.text
            return client.get("/api/health").json()["ledger"]

        failed = create("one")
        assert failed["saveFailed"] is True and failed["decisions"] == 1 and failed["kept"] == "azure-storage"
        assert blob.content is None
        assert create("two") == {**failed, "saveFailed": False, "decisions": 2}
        assert titles(blob.content) == {"one", "two"}
    lines = capsys.readouterr().err
    saved = [line for line in map(json.loads, lines.splitlines()) if line["event"] == "records_saved"]
    assert [(line["status"], line.get("error", False)) for line in saved] == [
        ("records_unavailable", True),
        ("ok", False),
    ]
    for private in ("hcwsamplest01", FAKE_TOKEN, "do not repeat", sample_decision["context"][:20]):
        assert private not in lines


def test_who_made_the_change_is_told_that_it_is_not_saved_yet(blob, blob_store, sample_decision):
    async def run() -> None:
        ledger, records = await started(blob_store())
        async with Client(build_mcp_server(ledger, records=records)) as client:
            blob.plan = [503]
            for says in (True, False):
                answer = await client.call_tool("adr_create", {"decision": sample_decision})
                assert not answer.is_error and answer.structured_content["decisionId"]
                assert any("Not saved yet" in part.text for part in answer.content) is says

    asyncio.run(run())


def test_a_failed_save_is_made_up_for_though_nobody_changes_anything(blob, blob_store, decision):
    async def run() -> None:
        waits: list[float] = []

        async def sleep(seconds: float) -> None:
            waits.append(seconds)
            if len(waits) == 4:
                raise asyncio.CancelledError

        ledger = InMemoryLedger()
        records = Records(ledger, blob_store(), sleep=sleep)
        await records.load()
        ledger.add_decision(decision("one"))
        blob.plan = [503, 503]
        await records.save()
        before = len(blob.requests)
        with pytest.raises(asyncio.CancelledError):
            await records.keep_trying()
        assert waits == [module.RETRY_SECONDS] * 4 and titles(blob.content) == {"one"} and not records.save_failed
        assert len(blob.requests) == before + 2, "once it is saved, there is nothing left to try"

    asyncio.run(run())


def test_what_could_not_be_written_and_read_back_is_refused_at_the_door(blob, blob_store, sample_decision):
    deep: object = 1
    for _ in range(300):
        deep = [deep]
    claim = sample_decision["claims"][0]

    async def run() -> None:
        ledger, records = await started(blob_store())
        server = build_mcp_server(ledger, records=records)
        for value, fine in ((deep, False), ([[[1]] * 9] * 9, True)):
            spoiled = {**claim, "parameters": {"unknown": value}}
            try:
                await server.call_tool("adr_create", {"decision": {**sample_decision, "claims": [spoiled]}})
            except ToolError as exc:
                assert not fine and "nested too deep" in str(exc) and not ledger.decisions
            else:
                assert fine
            await records.save()
            assert not records.save_failed

    asyncio.run(run())


def test_expired_evidence_makes_room_before_a_save_is_given_up(tmp_path, decision, sample_export, monkeypatch):
    path = tmp_path / "records.json"

    async def run() -> None:
        ledger, records = await started(FileRecords(str(path)))
        ledger.add_decision(decision("one"))
        await records.save()
        monkeypatch.setattr(module, "MAX_RECORDS_BYTES", len(path.read_bytes()) + 1000)
        evidence_id = add_export(ledger, sample_export)
        ledger.evidence[evidence_id] = ledger.evidence[evidence_id].model_copy(
            update={"expiresAt": datetime.now(UTC) - timedelta(hours=1)}
        )
        await records.save()
        assert not records.save_failed and not ledger.evidence and titles(path.read_bytes()) == {"one"}

    asyncio.run(run())


def test_what_could_not_be_saved_is_tried_once_more_at_shutdown(tmp_path, decision, monkeypatch):
    path = tmp_path / "records.json"
    ledger = InMemoryLedger()
    with TestClient(create_app(ledger=ledger, env={"CC_LOG_SILENT": "1", "CC_RECORDS_FILE": str(path)})):
        ledger.add_decision(decision("one"))
        assert not path.exists()
    assert titles(path.read_bytes()) == {"one"}


def test_a_file_save_that_stops_half_way_leaves_the_old_records_whole(tmp_path, decision, monkeypatch):
    path = tmp_path / "records.json"

    async def run() -> None:
        ledger, records = await started(FileRecords(str(path)))
        ledger.add_decision(decision("one"))
        await records.save()
        before = path.read_bytes()

        def full(*_: object) -> None:
            raise OSError("no space left on device")

        ledger.add_decision(decision("two"))
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", full)
            await records.save()
        assert records.save_failed and path.read_bytes() == before
        assert [p.name for p in tmp_path.iterdir()] == ["records.json"], "no half-written copy is left behind"
        await records.save()
        assert not records.save_failed and titles(path.read_bytes()) == {"one", "two"}

    asyncio.run(run())


@pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")
def test_records_that_grew_too_large_or_that_no_start_would_accept_are_never_written(tmp_path, decision, monkeypatch):
    path = tmp_path / "records.json"

    async def run() -> None:
        ledger, records = await started(FileRecords(str(path)))
        ledger.decisions["dec_1"] = decision("one").model_copy(update={"title": 5})  # not a valid record
        await records.save()
        assert records.save_failed and not path.exists()
        ledger.decisions["dec_1"] = decision("one")
        with monkeypatch.context() as patch:
            patch.setattr(module, "MAX_RECORDS_BYTES", 10)
            await records.save()
        assert records.save_failed and not path.exists()

    asyncio.run(run())


# ------------------------------------------------------------------------------------------------ two copies at once


def test_two_copies_add_to_each_other(places, decision):
    async def run() -> None:
        old, old_records = await started(places())
        new, new_records = await started(places())
        old.add_decision(decision("from the old one"))
        await old_records.save()
        new.add_decision(decision("from the new one"))
        await new_records.save()  # refused by the store, then merged and written
        assert not new_records.save_failed and len(new.decisions) == 2
        old.add_decision(decision("again from the old one"))
        await old_records.save()
        assert not old_records.save_failed
        last, _ = await started(places())
        assert {d.title for d in last.decisions.values()} == {
            "from the old one",
            "from the new one",
            "again from the old one",
        }

    asyncio.run(run())


def test_when_people_changed_the_same_record_in_both_the_first_one_stored_stands(places, decision, capsys):
    record = decision("one")

    async def run() -> None:
        first, first_records = await started(places())
        first.add_decision(record)
        await first_records.save()
        second, second_records = await started(places())
        for ledger, title in ((first, "what the first says"), (second, "what the second says")):
            ledger.decisions[record.decisionId] = record.model_copy(update={"title": title})
        await first_records.save()
        second.add_decision(decision("something else"))
        await second_records.save()
        # it is said, the first one counts, and nothing else is held up by it
        assert (second_records.overruled, second_records.save_failed, first_records.overruled) == (1, False, 0)
        assert second.decisions[record.decisionId].title == "what the first says"
        second.add_decision(decision("later"))
        await second_records.save()
        kept, _ = await started(places())
        assert {d.title for d in kept.decisions.values()} == {"what the first says", "something else", "later"}

    asyncio.run(run())
    assert '"records_conflict"' in capsys.readouterr().err


def test_both_copies_checking_the_same_decision_never_stops_the_saving(places, decision, sample_export):
    """An update runs the old and the new copy side by side, and each check rewrites what is open."""
    record = decision("one")
    export = json.dumps(sample_export)

    def check(ledger: InMemoryLedger):
        return evaluate(ledger, ledger.get_decision(record.decisionId))

    async def run() -> None:
        old, old_records = await started(places())
        old.add_decision(record)
        add_export(old, json.loads(export))
        await old_records.save()
        new, new_records = await started(places())
        for _ in range(3):  # the first time each opens a contradiction and a review of its own, later both update them
            assert check(old).summary.contradicted and check(new).summary.contradicted
            await old_records.save()
            new.add_decision(decision("unrelated"))
            await new_records.save()
            assert not new_records.save_failed and new_records.overruled == 0
        kept, _ = await started(places())
        assert len(kept.decisions) == 4 and len(kept.evaluations[record.decisionId]) == 6
        open_now = [(c.claimId, c.resourceId) for c in kept.open_contradictions()]
        assert open_now and len(open_now) == len(set(open_now)), "one contradiction, not one for each copy"
        assert len(kept.open_proposals()) == 1

    asyncio.run(run())


def test_a_persons_answer_counts_for_more_than_a_check_in_the_other_copy():
    def proposal(status: str, by: str = "") -> dict:
        return {"proposalId": "p", "decisionId": "d", "kind": "k", "claimIds": ["c"], "status": status, "by": by,
                "evidenceIds": []}  # fmt: skip

    def both(mine: dict, theirs: dict) -> tuple[dict, dict, int]:
        def side(record: dict, answer: str) -> dict:
            approvals = {answer: {"proposalId": "p"}} if record["status"] in ("approved", "rejected") else {}
            return {"proposals": {"p": record}, "approvals": approvals, "evaluatedProposals": ["p"]}

        base = {"proposals": {"p": proposal("open")}, "approvals": {}, "evaluatedProposals": ["p"]}
        result, overruled = merged(base, side(mine, "mine"), side(theirs, "theirs"))
        return result["proposals"]["p"], result["approvals"], overruled

    updated = proposal("open", "x")
    approved, rejected, closed = map(proposal, ("approved", "rejected", "expired"))
    for weaker, stronger in ((updated, approved), (updated, closed), (closed, rejected)):
        assert both(weaker, stronger)[0] == both(stronger, weaker)[0] == stronger
    assert both(proposal("open", "mine"), proposal("open", "theirs"))[0]["by"] == "mine"
    assert both(approved, rejected) == (
        rejected,
        {"theirs": {"proposalId": "p"}},
        1,
    )  # the answer that gave way is gone


def test_of_two_states_of_a_contradiction_closed_counts_and_then_the_later_check():
    def state(seen: int, closed: int | None = None) -> dict:
        about = {"claimId": "c", "decisionId": "d", "resourceId": "r", "observed": {}, "evidenceIds": []}
        return {**about, "lastSeenAt": f"2026-12-26T0{seen}:00:00Z", "resolvedAt": closed}

    def both(mine: dict, theirs: dict) -> dict:
        return merged({"contradictions": {"x": state(1)}}, *({"contradictions": {"x": s}} for s in (mine, theirs)))[0][
            "contradictions"
        ]["x"]

    assert both(state(3), state(2)) == both(state(2), state(3)) == state(3)
    assert both(state(3), state(1, 2)) == both(state(1, 2), state(3)) == state(1, 2)


def tool_calls(ledger: InMemoryLedger, *calls: tuple[str, dict]) -> None:
    async def run() -> None:
        async with Client(build_mcp_server(ledger)) as client:
            for name, arguments in calls:
                answer = await client.call_tool(name, arguments)
                assert not answer.is_error, answer.content

    asyncio.run(run())


def copies(ledger: InMemoryLedger, *calls: tuple[str, dict]) -> dict:
    """What a copy of the appliance that starts from `ledger` holds after these calls."""
    copy = InMemoryLedger()
    copy.load(ledger.dump())
    tool_calls(copy, *calls)
    return copy.dump()


def replacing(decision, *, accepted: bool) -> tuple[InMemoryLedger, str, str]:
    """An old decision, and a draft that replaces it."""
    ledger = InMemoryLedger()
    old, new = decision("old"), decision("new")
    ledger.add_decision(old)
    ledger.add_decision(new.model_copy(update={"supersedes": [old.decisionId]}))
    if accepted:
        tool_calls(ledger, ("adr_accept", {"decisionId": old.decisionId, "actorId": ACTOR}))
    return ledger, old.decisionId, new.decisionId


def test_a_decision_is_never_left_replaced_by_one_that_was_thrown_away(decision, sample_export):
    ledger, old, new = replacing(decision, accepted=True)
    add_export(ledger, sample_export)
    evaluate(ledger, ledger.get_decision(old))
    assert ledger.open_contradictions(old) and ledger.open_proposals(old)
    thrown_away = copies(ledger, ("adr_retire", {"decisionId": new, "actorId": ACTOR}))
    accepted = copies(ledger, ("adr_accept", {"decisionId": new, "actorId": ACTOR}))
    result, overruled = module.merged(ledger.dump(), accepted, thrown_away)
    after = InMemoryLedger()
    after.load(result)
    assert overruled == 1 and after.get_decision(new).status == "rejected"
    assert after.get_decision(old).status == "accepted" and after.get_decision(old).supersededBy is None
    assert after.open_contradictions(old) == ledger.open_contradictions(old)
    assert after.open_proposals(old) == ledger.open_proposals(old)


def test_undoing_a_replacement_keeps_what_a_person_answered(decision, sample_export):
    ledger, old, new = replacing(decision, accepted=True)
    add_export(ledger, sample_export)
    evaluate(ledger, ledger.get_decision(old))
    [review] = ledger.open_proposals(old)
    answer = {"proposalId": review.proposalId, "decision": "reject", "actorId": ACTOR}
    mine = copies(ledger, ("review_decide", answer), ("adr_accept", {"decisionId": new, "actorId": ACTOR}))
    theirs = copies(ledger, ("adr_retire", {"decisionId": new, "actorId": ACTOR}))
    after = InMemoryLedger()
    after.load(module.merged(ledger.dump(), mine, theirs)[0])
    assert after.get_decision(old).status == "accepted" and after.open_contradictions(old)
    assert after.get_proposal(review.proposalId).status == "rejected" and len(after.approvals) == 1


def test_of_a_chain_of_replacements_the_last_one_that_stands_is_in_use(decision):
    ledger, first, second = replacing(decision, accepted=True)
    third = decision("third").model_copy(update={"supersedes": [second]})
    ledger.add_decision(third)
    mine = copies(ledger, *(("adr_accept", {"decisionId": d, "actorId": ACTOR}) for d in (second, third.decisionId)))
    theirs = copies(ledger, ("adr_retire", {"decisionId": third.decisionId, "actorId": ACTOR}))
    result = module.merged(ledger.dump(), mine, theirs)[0]["decisions"]
    assert [result[d]["status"] for d in (first, second, third.decisionId)] == ["superseded", "accepted", "rejected"]


def test_what_was_declined_before_the_other_copy_found_it_is_not_asked_again(decision, sample_export):
    ledger, old, _ = replacing(decision, accepted=True)
    add_export(ledger, sample_export)
    mine = InMemoryLedger()
    mine.load(copies(ledger, ("drift_evaluate", {"decisionId": old})))
    [review] = mine.open_proposals(old)
    answer = {"proposalId": review.proposalId, "decision": "reject", "actorId": ACTOR}
    tool_calls(mine, ("review_decide", answer))
    theirs = copies(ledger, ("drift_evaluate", {"decisionId": old}))
    after = InMemoryLedger()
    after.load(module.merged(ledger.dump(), mine.dump(), theirs)[0])
    evaluate(after, after.get_decision(old))
    assert after.open_contradictions(old) and after.open_proposals(old) == []


def test_of_an_old_and_a_new_decision_accepted_in_two_copies_the_new_one_counts(decision):
    ledger, old, new = replacing(decision, accepted=False)
    sides = [copies(ledger, ("adr_accept", {"decisionId": key, "actorId": ACTOR})) for key in (old, new)]
    for mine, theirs in (sides, sides[::-1]):
        result = module.merged(ledger.dump(), mine, theirs)[0]["decisions"]
        assert result[new]["status"] == "accepted"
        assert (result[old]["status"], result[old]["supersededBy"]) == ("superseded", new)


def test_nothing_stays_open_about_a_decision_that_the_other_copy_took_out_of_use(decision, sample_export):
    ledger, old, _ = replacing(decision, accepted=True)
    add_export(ledger, sample_export)
    retired = copies(ledger, ("adr_retire", {"decisionId": old, "actorId": ACTOR}))
    checked = copies(ledger, ("drift_evaluate", {"decisionId": old}))
    after = InMemoryLedger()
    after.load(module.merged(ledger.dump(), checked, retired)[0])
    assert after.get_decision(old).status == "deprecated" and after.contradictions and after.proposals
    assert after.open_contradictions() == [] and after.open_proposals() == []


def test_evidence_that_one_copy_dropped_stays_when_the_other_judged_on_it(decision, sample_export):
    ledger, old, _ = replacing(decision, accepted=True)
    evidence = add_export(ledger, sample_export)
    checked = copies(ledger, ("drift_evaluate", {"decisionId": old}))
    dropped = ledger.dump()
    del dropped["evidence"][evidence]
    for mine, theirs in ((checked, dropped), (dropped, checked)):
        assert evidence in module.merged(ledger.dump(), mine, theirs)[0]["evidence"]
    assert evidence not in module.merged(ledger.dump(), dropped, ledger.dump())[0]["evidence"], "nothing cites it"


def test_a_write_whose_answer_was_lost_is_recognised_as_its_own(blob, blob_store, decision):
    record = decision("one")

    async def run() -> None:
        ledger, records = await started(blob_store())
        blob.plan = ["lost"]
        ledger.add_decision(record)
        await records.save()
        assert records.save_failed and titles(blob.content) == {"one"}
        ledger.decisions[record.decisionId] = record.model_copy(update={"title": "changed since"})
        await records.save()
        assert not records.save_failed and titles(blob.content) == {"changed since"}

    asyncio.run(run())


def test_records_removed_behind_its_back_are_written_afresh(blob, blob_store, decision):
    async def run() -> None:
        ledger, records = await started(blob_store())
        ledger.add_decision(decision("one"))
        await records.save()
        blob.content = None
        ledger.add_decision(decision("two"))
        await records.save()
        assert not records.save_failed and titles(blob.content) == {"one", "two"}

    asyncio.run(run())


def test_a_place_that_changes_every_time_ends_as_a_failed_save(blob, blob_store, decision):
    async def run() -> None:
        ledger, records = await started(blob_store())
        ledger.add_decision(decision("one"))
        blob.content = json.dumps(InMemoryLedger().dump()).encode()
        blob.plan = [412, "ok"] * 10
        await records.save()
        assert records.save_failed and titles(blob.content) == set()
        assert sum(r.method == "PUT" for r in blob.requests) == module.SAVE_TRIES

    asyncio.run(run())


def test_a_newer_version_wrote_something_this_one_cannot_read(blob, blob_store, decision):
    newer = b'{"schemaVersion":"999"}'

    async def run() -> None:
        ledger, records = await started(blob_store())
        blob.put(newer)
        ledger.add_decision(decision("one"))
        for _ in range(3):
            await records.save()
            assert records.save_failed and blob.content == newer

    asyncio.run(run())


def test_both_copies_past_checks_of_one_decision_are_kept_in_order():
    first, here, there = ({"evaluatedAt": f"2026-12-26T0{hour}:00:00Z"} for hour in (1, 3, 2))
    result = merged({"evaluations": {"dec_1": [first]}}, {"evaluations": {"dec_1": [first, here]}},
                    {"evaluations": {"dec_1": [first, there]}})  # fmt: skip
    assert result == ({"evaluations": {"dec_1": [first, there, here]}}, 0)


def test_merging_carries_removals_and_keeps_the_order_of_time():
    base = {"schemaVersion": "1", "evidence": {"ev_1": 1, "ev_2": 1}, "evaluatedProposals": ["p1"]}
    mine = {"schemaVersion": "1", "evidence": {"ev_2": 1, "ev_4": 1}, "evaluatedProposals": ["p1", "p3"]}
    theirs = {"schemaVersion": "1", "evidence": {"ev_1": 1, "ev_2": 1, "ev_3": 1}, "evaluatedProposals": ["p1", "p2"]}
    result, _ = merged(base, mine, theirs)
    assert list(result["evidence"]) == ["ev_2", "ev_3", "ev_4"]
    assert result["evaluatedProposals"] == ["p1", "p2", "p3"]
    # removed here and changed there: also two answers
    # removed here, but changed by the other copy: it stays
    assert merged(base, mine, {**theirs, "evidence": {"ev_1": 9}})[0]["evidence"]["ev_1"] == 9


# ------------------------------------------------------------------------------------------------------ settings


BLOB = {"CC_RECORDS_BLOB_URL": URL, "CC_RECORDS_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID}


def test_the_settings_choose_the_place(tmp_path):
    assert store_for(Settings.from_env({})) is None and Records(InMemoryLedger()).kept == "memory"
    assert isinstance(store_for(Settings.from_env({"CC_RECORDS_FILE": str(tmp_path / "r.json")})), FileRecords)
    store = store_for(Settings.from_env(BLOB))
    assert isinstance(store, BlobRecords) and repr(store) == "BlobRecords()"


@pytest.mark.parametrize(
    ("env", "says"),
    [
        ({**BLOB, "CC_RECORDS_FILE": "records.json"}, "both set"),
        ({"CC_RECORDS_BLOB_URL": URL}, "need each other"),
        ({"CC_RECORDS_IDENTITY_CLIENT_ID": FAKE_IDENTITY_CLIENT_ID}, "need each other"),
        ({**BLOB, "CC_RECORDS_IDENTITY_CLIENT_ID": "hcw-sample-id"}, "must be the client id"),
        *(
            ({**BLOB, "CC_RECORDS_BLOB_URL": url}, "must be https://<account>")
            for url in (
                URL.replace("https", "http"),
                URL.replace("windows.net", "windows.net.example.test"),
                URL.replace("hcwsamplest01.blob", "hcwsamplest01.file"),
                URL.replace("https://", "https://someone@"),
                URL.replace(".net/", ".net:444/"),
                URL + "?sv=1&sig=do-not-repeat-me",
                URL + "#x",
                URL + "\n",
                URL.replace("ledger.json", "../ledger.json"),
                URL.replace("/ledger.json", ""),
                URL.replace(".json", ".txt"),
            )
        ),
        ({"CC_READ_EVERY_HOURS": "169"}, "between 0 (off) and 168"),
        ({"CC_READ_EVERY_HOURS": "-1"}, "CC_READ_EVERY_HOURS"),
        ({"CC_READ_EVERY_HOURS": "often"}, "CC_READ_EVERY_HOURS"),
        ({"CC_READ_EVERY_HOURS": "6", "CC_WEB_SUBSCRIPTION_IDS": SUBSCRIPTION}, "set CC_AZMCP_MODE"),
        ({"CC_READ_EVERY_HOURS": "6", "CC_AZMCP_MODE": "recorded"}, "needs CC_WEB_SUBSCRIPTION_IDS"),
    ],
)
def test_a_half_finished_setup_is_refused_without_repeating_it(env, says):
    if env.get("CC_RECORDS_BLOB_URL", "").endswith("\n"):
        settings = {
            "records_blob_url": env["CC_RECORDS_BLOB_URL"],
            "records_identity_client_id": FAKE_IDENTITY_CLIENT_ID,
        }
        with pytest.raises(ValueError, match="must be https"):
            Settings(**settings)
        return
    with pytest.raises(ValueError) as raised:
        Settings.from_env(env)
    assert says in str(raised.value)
    for private in ("hcwsamplest01", "do-not-repeat-me", FAKE_IDENTITY_CLIENT_ID):
        assert private not in str(raised.value)


def test_what_is_kept_is_what_was_redacted(tmp_path, sample_export):
    """The ledger never holds the raw payload, so the file cannot either."""
    path = tmp_path / "records.json"
    payload = {
        **sample_export,
        "data": [{**sample_export["data"][0], "tags": dict.fromkeys(["password"], "do-not-keep-me")}],
    }

    async def run() -> None:
        ledger, records = await started(FileRecords(str(path)))
        async with Client(build_mcp_server(ledger, records=records)) as client:
            answer = await client.call_tool(
                "evidence_ingest",
                {
                    "kind": "arg-export",
                    "evidenceClass": "imported",
                    "payload": payload,
                    "subject": {"scope": "subscription", "subscriptionId": SUBSCRIPTION},
                    "provenance": {"sourceType": "upload"},
                },
            )
            assert not answer.is_error

    asyncio.run(run())
    assert path.exists() and b"do-not-keep-me" not in path.read_bytes()
