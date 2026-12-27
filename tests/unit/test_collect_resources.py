"""The last part of a collection run: what is in every resource group, one question for each group, kept as one record.
Whatever was not read is said, by code, and the record is marked as cut short; nothing stands in for it."""

from __future__ import annotations

import asyncio
import importlib
from itertools import count
from types import SimpleNamespace

import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import CollectionRun, Evidence

from cloud_crawler_appliance.mcp_host import HostError, RecordedAzureMcpHost, collect
from cloud_crawler_appliance.mcp_host.host import ToolResult

SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
DEV, PROD = "rg-hcw-sample-dev", "rg-hcw-sample-prod"
LISTS = "group_resource_list"


class ScriptedHost(RecordedAzureMcpHost):
    """The recordings, except for the calls `answers` names: by (tool, resource group), an error or a result."""

    answers: dict[tuple[str, str | None], HostError | dict]

    async def call(self, tool: str, arguments: dict) -> ToolResult:
        scripted = self.answers.get((tool, arguments.get("resource-group")))
        if scripted is None:
            return await super().call(tool, arguments)
        self.calls.append((tool, arguments))
        if isinstance(scripted, HostError):
            raise scripted
        return ToolResult(**{"tool": tool, "arguments": arguments, "structured": None, "text": ""} | NAMED | scripted)


NAMED = {"server_name": "Azure MCP Server", "server_version": "3.0.0", "protocol_version": ""}


@pytest.fixture
def run(recordings_dir):
    def _run(answers: dict | None = None, **options) -> tuple[CollectionRun, Evidence | None, list[str]]:
        """The run, the record of what is in the groups (None: there is none), and the groups that were asked for."""
        host = ScriptedHost.from_directory(recordings_dir)
        host.answers = answers or {}
        ledger = InMemoryLedger()
        done = asyncio.run(collect(host, ledger, subscription_id=SUBSCRIPTION, **options))
        assert done.summary["evidence"] == len(ledger.evidence) and done.summary["errors"] == len(done.errors)
        records = [e for e in ledger.evidence.values() if e.provenance.tool == LISTS]
        assert len(records) <= 1
        asked = [arguments["resource-group"] for tool, arguments in host.calls if tool == LISTS]
        return done, records[0] if records else None, asked

    return _run


def statuses(done: CollectionRun) -> list[str]:
    return [s.status for s in done.sources if s.tool == LISTS]


def test_every_group_is_read_into_one_record_for_the_subscription(run):
    done, record, asked = run()
    assert sorted(asked) == [DEV, PROD] and statuses(done) == ["ok"] and done.errors == []
    assert len(record.payload["rows"]) == 14 and record.payload["truncated"] is False
    assert {r["resourceGroup"] for r in record.payload["rows"]} == {DEV, PROD}
    assert record.subject.subscriptionId == SUBSCRIPTION and record.collectionRunId == done.runId
    assert set(record.provenance.parametersRedacted) == {"subscription"}  # the same question on the next run
    assert record.provenance.serverVersion.startswith("3.0.0")
    assert done.sources[-1].itemCount == 14 and done.sources[-1].evidenceIds == [record.evidenceId]


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (HostError("server_timeout", "x"), "server_timeout"),
        ({"is_error": True, "structured": {"resources": []}}, "tool_error"),
        ({"text": '{"status": 403, "message": "no", "results": {"resources": []}}'}, "tool_error"),
        ({"text": "no rows here"}, "tool_error"),
        ({"structured": {"resources": "all of them"}}, "tool_error"),
    ],
)
def test_one_failing_group_leaves_a_list_that_says_it_is_not_whole(run, answer, code):
    done, record, asked = run({(LISTS, PROD): answer})
    assert sorted(asked) == [DEV, PROD]  # asked once each, whichever failed
    assert statuses(done) == ["ok", code] and done.errors == [code]
    assert [r["name"] for r in record.payload["rows"]] == ["hcwsamplestdev01"] and record.payload["truncated"] is True


def test_when_every_group_fails_there_is_no_list(run):
    failed = HostError("server_auth", "x")
    done, record, asked = run({(LISTS, DEV): failed, (LISTS, PROD): failed})
    assert record is None and len(asked) == 2 and statuses(done) == ["server_auth"] and done.errors == ["server_auth"]


@pytest.mark.parametrize("answer", [HostError("server_timeout", "x"), {"text": "2 resource groups"}])
def test_without_the_groups_nothing_is_asked_about_them(run, answer):
    done, record, asked = run({("group_list", None): answer})
    assert record is None and asked == [] and statuses(done) == ["tool_error"]
    assert done.errors[-1] == "tool_error" and len(done.errors) == 2  # the groups, and what is in them


def test_a_subscription_without_groups_has_no_resources_and_that_is_an_answer(run):
    done, record, asked = run({("group_list", None): {"structured": {"groups": []}}})
    assert asked == [] and statuses(done) == ["ok"] and done.errors == []
    assert record.payload["rows"] == [] and record.payload["truncated"] is False


def test_a_run_out_of_time_keeps_what_it_read_and_says_so(run, monkeypatch):
    module = importlib.import_module("cloud_crawler_appliance.mcp_host.collect")
    clock = count(0, module.RESOURCES_SECONDS * 0.75)  # the second group would start after the time is up
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    done, record, asked = run()
    assert len(asked) == 1 and statuses(done) == ["ok", "server_timeout"] and done.errors == ["server_timeout"]
    assert {r["resourceGroup"] for r in record.payload["rows"]} == set(asked) and record.payload["truncated"] is True
    monkeypatch.setattr(module, "RESOURCES_SECONDS", -1)
    done, record, asked = run()
    assert record is None and asked == [] and statuses(done) == ["server_timeout"]


def test_more_resources_than_the_limit_are_refused_not_cut(run):
    done, record, _ = run(max_rows=13)  # neither group alone is over it; the 14 together are
    assert record is None and statuses(done) == ["too_many_rows"] and done.errors == ["too_many_rows"]
    done, record, _ = run(max_rows=14)
    assert len(record.payload["rows"]) == 14 and done.errors == []


def test_of_a_subscription_that_may_be_read_in_part_no_answer_is_taken_for_the_whole(run):
    done, record, _ = run(partly_read=(SUBSCRIPTION,))
    assert done.errors == [] and record.payload["truncated"] is True and len(record.payload["rows"]) == 14
    assert run(partly_read=("00000000-0000-0000-0000-000000000004",))[1].payload["truncated"] is False
