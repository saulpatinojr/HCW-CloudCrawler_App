"""Azure MCP Server 3.0.0 answers with one JSON text and no structured content (seen against real Azure on
2026-12-26, where every tool was recorded as `ok` with 0 rows). These tests hold the host to that shape."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import IdentityMode

from cloud_crawler_appliance.mcp_host import RecordedAzureMcpHost
from cloud_crawler_appliance.mcp_host.collect import collect
from cloud_crawler_appliance.mcp_host.host import HostError, ToolResult, evidence_from_result

SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"


def wrapped(results: object, status: object = 200) -> str:
    return json.dumps({"status": status, "message": "Success", "results": results, "duration": 5})


def evidence(text: str):
    result = ToolResult("group_list", {"subscription": SUBSCRIPTION}, None, text, "Azure MCP Server", "3.0.0", "")
    return evidence_from_result(result, identity_mode=IdentityMode.NONE, now=datetime.now(UTC))


def run(host) -> tuple:
    ledger = InMemoryLedger()
    return asyncio.run(collect(host, ledger, subscription_id=SUBSCRIPTION)), ledger


def as_live(host: RecordedAzureMcpHost, make_text) -> RecordedAzureMcpHost:
    host.recordings = [replace(r, structured=None, text=make_text(r)) for r in host.recordings]
    return host


def test_the_live_shape_gives_the_same_rows_as_structured_content(recordings_dir):
    structured, _ = run(RecordedAzureMcpHost.from_directory(recordings_dir))
    live, ledger = run(
        as_live(RecordedAzureMcpHost.from_directory(recordings_dir), lambda recording: wrapped(recording.structured))
    )
    assert live.summary == structured.summary == {"evidence": 10, "rows": 24, "errors": 0}
    assert [s.itemCount for s in live.sources] == [s.itemCount for s in structured.sources]
    assert len(ledger.evidence) == 10


def test_an_answer_no_row_can_be_read_from_is_an_error_not_an_empty_success(recordings_dir):
    result, ledger = run(as_live(RecordedAzureMcpHost.from_directory(recordings_dir), lambda _: "2 resource groups"))
    assert result.errors == ["tool_error"] * 10 and {s.status for s in result.sources} == {"tool_error"}
    assert len(ledger.evidence) == 0


def test_an_empty_list_is_a_real_answer():
    assert evidence(wrapped({"groups": []})).payload["rows"] == []


@pytest.mark.parametrize("status", [400, 401, 403, 404, 500])
def test_a_failed_status_inside_the_text_is_a_tool_error(status):
    with pytest.raises(HostError) as caught:
        evidence(wrapped({"groups": []}, status))
    assert caught.value.code == "tool_error"


@pytest.mark.parametrize("text", ["plain words", "[1]", '{"status": 200}', wrapped(None), wrapped({}, True), "NaN"])
def test_text_that_is_not_the_wrapper_is_kept_as_text(text):
    assert evidence(text).payload == {"content": text}
