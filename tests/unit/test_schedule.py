"""Reading Azure on a timer (schedule.py), against the recordings: when it reads, what it leaves behind, and that it
never runs beside a read a person started."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from fastapi.testclient import TestClient
from mcp.client import Client

from cloud_crawler_appliance import schedule
from cloud_crawler_appliance.api import create_app
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_host import HostError, RecordedAzureMcpHost, collect
from cloud_crawler_appliance.mcp_server import build_mcp_server
from cloud_crawler_appliance.records import FileRecords, Records
from cloud_crawler_appliance.security import logging as logs

ACTOR = "00000000-0000-0000-0000-000000000012"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ENV = {"CC_AZMCP_MODE": "recorded", "CC_WEB_SUBSCRIPTION_IDS": SUBSCRIPTION, "CC_READ_EVERY_HOURS": "6"}
SIX_HOURS = timedelta(hours=6)


@pytest.fixture(autouse=True)
def loud_logs():
    logs.configure(silent=False)


@pytest.fixture
def host(recordings_dir) -> RecordedAzureMcpHost:
    return RecordedAzureMcpHost.from_directory(recordings_dir)


@pytest.fixture
def ledger(made_decision, observations_decision) -> InMemoryLedger:
    """One accepted decision and one that nobody accepted."""
    ledger = InMemoryLedger()
    for status in ("accepted", "proposed"):
        ledger.add_decision(made_decision(observations_decision, status=status))
    return ledger


def test_the_first_read_waits_only_when_the_newest_one_is_recent(host):
    now = datetime.now(UTC)
    ledger = InMemoryLedger()

    def wait(*others: str) -> timedelta:
        return schedule.first_wait(ledger, (SUBSCRIPTION, *others), SIX_HOURS, now)

    assert wait() == timedelta(0)

    async def read(at: datetime) -> None:
        await collect(host, ledger, subscription_id=SUBSCRIPTION, now=at)

    asyncio.run(read(now - timedelta(hours=7)))
    assert wait() == timedelta(0)
    asyncio.run(read(now - timedelta(hours=2)))
    assert timedelta(hours=3, minutes=59) < wait() <= timedelta(hours=4, minutes=1)
    # an update came while the second of two subscriptions was still to be read: it does not wait for the first
    assert wait("00000000-0000-0000-0000-000000000004") == timedelta(0)
    # evidence a person handed in is not a read of Azure
    for key, record in ledger.evidence.items():
        ledger.evidence[key] = record.model_copy(update={"collectionRunId": None})
    assert wait() == timedelta(0)


def test_a_round_reads_checks_accepted_decisions_and_saves(ledger, host, tmp_path, monkeypatch, capsys):
    path = tmp_path / "records.json"
    waits: list[float] = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float) -> None:
        if seconds:
            waits.append(seconds)
            raise asyncio.CancelledError
        await real_sleep(0)

    async def run() -> None:
        records = Records(ledger, FileRecords(str(path)))
        monkeypatch.setattr(schedule.asyncio, "sleep", sleep)
        await schedule.read_on_a_timer(Settings.from_env(ENV), ledger, host, records, asyncio.Lock())

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    assert waits == [SIX_HOURS.total_seconds()], "the first read came at once, the next one after the interval"
    kept = json.loads(path.read_bytes())
    [accepted] = [d.decisionId for d in ledger.decisions.values() if d.status.value == "accepted"]
    assert len(kept["evidence"]) == 10 and {f["decisionId"] for f in kept["findings"].values()} == {accepted}
    [read] = [e for e in map(json.loads, capsys.readouterr().err.splitlines()) if e["event"] == "scheduled_read"]
    assert read["evidence"] == 10 and read["errors"] == 0


def test_a_round_that_fails_is_logged_and_the_next_one_goes_on(ledger, host, monkeypatch, capsys):
    opened: list[int] = []
    waits: list[float] = []
    real_sleep = asyncio.sleep

    class Failing(RecordedAzureMcpHost):
        async def __aenter__(self):
            opened.append(1)
            if len(opened) == 1:
                raise HostError("server_unreachable", "no address here")
            if len(opened) == 2:
                raise RuntimeError("do-not-repeat-me")
            return self

    async def sleep(seconds: float) -> None:
        if seconds:
            waits.append(seconds)
            if len(waits) == 3:
                raise asyncio.CancelledError
        await real_sleep(0)

    async def run() -> None:
        monkeypatch.setattr(schedule.asyncio, "sleep", sleep)
        reading = asyncio.Lock()
        try:
            await schedule.read_on_a_timer(
                Settings.from_env(ENV), ledger, Failing(recordings=host.recordings), Records(ledger), reading
            )
        finally:
            assert not reading.locked()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    assert len(opened) == 3 and len(ledger.evidence) == 10
    out = capsys.readouterr().err
    first, second, third = [e for e in map(json.loads, out.splitlines()) if e["event"] == "scheduled_read"]
    assert first["status"] == "server_unreachable" and second["error"] and third["evidence"] == 10
    assert "do-not-repeat-me" not in out and "no address here" not in out


def test_decisions_are_checked_though_azure_could_not_be_read(ledger, host):
    """Otherwise the last verdicts would stand on readings that ran out."""

    class Down(RecordedAzureMcpHost):
        async def __aenter__(self):
            raise HostError("server_unreachable", "no address here")

    async def run() -> None:
        settings, records, reading = Settings.from_env(ENV), Records(ledger), asyncio.Lock()
        assert await schedule.read_once(settings, ledger, host, records, reading) is True
        [accepted] = ledger.list_decisions(status="accepted")
        assert ledger.evaluations[accepted.decisionId][-1].summary.supported
        for key, record in ledger.evidence.items():
            ledger.evidence[key] = record.model_copy(update={"expiresAt": datetime.now(UTC)})
        with pytest.raises(HostError):
            await schedule.read_once(settings, ledger, Down(recordings=host.recordings), records, reading)
        last = ledger.evaluations[accepted.decisionId][-1].summary
        assert (last.supported, last.contradicted) == (0, 0) and last.unknown

    asyncio.run(run())


def test_a_read_by_hand_and_a_timed_one_never_run_at_once(ledger, host):
    async def run() -> None:
        going, go_on = asyncio.Event(), asyncio.Event()

        class Slow(RecordedAzureMcpHost):
            async def call(self, tool, arguments):
                going.set()
                await go_on.wait()
                return await super().call(tool, arguments)

        slow, reading, records = Slow(recordings=host.recordings), asyncio.Lock(), Records(ledger)
        settings = Settings.from_env(ENV)
        async with Client(build_mcp_server(ledger, host=slow, records=records, reading=reading)) as client:

            async def by_hand():
                return await client.call_tool(
                    "collection_run_azure", {"subscriptionId": SUBSCRIPTION, "actorId": ACTOR}
                )

            timed = asyncio.create_task(schedule.read_once(settings, ledger, slow, records, reading))
            await going.wait()
            refused = await by_hand()
            assert refused.is_error and "overloaded: another collection run" in refused.content[0].text
            assert not ledger.evidence
            # the other tools do not wait for it
            assert not (await client.call_tool("adr_list", {})).is_error
            go_on.set()
            await timed

            # and the other way round, the timed one waits its turn
            going.clear()
            go_on.clear()
            hand = asyncio.create_task(by_hand())
            await going.wait()
            timed = asyncio.create_task(schedule.read_once(settings, ledger, slow, records, reading))
            await asyncio.sleep(0.05)
            assert not timed.done() and len(ledger.evidence) == 10
            go_on.set()
            assert not (await hand).is_error
            await timed
            # the newest answer to each question, and what the last two checks cite of the ones before
            assert len({e.collectionRunId for e in ledger.evidence.values()}) > 1 and len(ledger.evidence) == 13

    asyncio.run(run())


def test_the_appliance_starts_the_timer_and_stops_it_cleanly(recordings_dir, tmp_path):
    env = {
        **ENV,
        "CC_LOG_SILENT": "1",
        "CC_AZMCP_RECORDINGS": str(recordings_dir),
        "CC_RECORDS_FILE": str(tmp_path / "records.json"),
    }
    with TestClient(create_app(env=env), base_url="http://127.0.0.1:8080") as client:
        page = client.get("/api/page").json()
        assert (page["readEveryHours"], page["kept"], page["evidenceTtlHours"]) == (6, "file", 24)
        for _ in range(100):
            if client.get("/api/health").json()["ledger"]["evidence"] == 10:
                break
        else:
            pytest.fail("the first read never came")
    assert len(json.loads((tmp_path / "records.json").read_bytes())["evidence"]) == 10


def test_a_stop_in_the_middle_of_a_read_is_clean(recordings_dir):
    class Never(RecordedAzureMcpHost):
        async def call(self, tool, arguments):
            await asyncio.Event().wait()

    host = Never(recordings=RecordedAzureMcpHost.from_directory(recordings_dir).recordings)
    with TestClient(create_app(env={**ENV, "CC_LOG_SILENT": "1"}, host=host)) as client:
        assert client.get("/api/health").status_code == 200
