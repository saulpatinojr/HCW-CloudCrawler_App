"""Runs tests/unit/web/*.test.mjs: the page's own code, in Node, against real answers of the tools."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from cloud_crawler_core.ledger import InMemoryLedger
from mcp.client import Client

from cloud_crawler_appliance.mcp_host import RecordedAzureMcpHost
from cloud_crawler_appliance.mcp_server import build_mcp_server
from cloud_crawler_appliance.security import logging as logs

ROOT = Path(__file__).resolve().parents[2]
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ACTOR = "00000000-0000-0000-0000-000000000012"
NODE = shutil.which("node")


async def _answers() -> dict:
    """What the tools say after a person accepted the sample decision and read the recorded Azure once."""
    async with Client(
        build_mcp_server(InMemoryLedger(), host=RecordedAzureMcpHost.from_directory(ROOT / "samples" / "azure-mcp"))
    ) as client:

        async def call(name: str, **arguments):
            result = await client.call_tool(name, arguments)
            assert not result.is_error, result.content
            return result.structured_content

        sample = json.loads((ROOT / "samples" / "decision-azure-observations.json").read_text(encoding="utf-8"))
        decision_id = (await call("adr_create", decision=sample))["decisionId"]
        await call("adr_accept", decisionId=decision_id, actorId=ACTOR)
        await call("collection_run_azure", subscriptionId=SUBSCRIPTION, actorId=ACTOR)
        await call("drift_evaluate", decisionId=decision_id)
        listed = (await call("evidence_list"))["evidence"]
        return {
            "decision": await call("adr_get", decisionId=decision_id),
            "drift": await call("drift_list", decisionId=decision_id, latestOnly=True, limit=200),
            "evidence": listed,
            "records": [(await call("evidence_get", evidenceId=e["evidenceId"]))["evidence"] for e in listed],
            **await _through_the_engine(call),
        }


async def _through_the_engine(call) -> dict:
    """Every rule and every starting point the form has (web/every-rule.mjs), saved, accepted and checked."""
    subject = {"scope": "subscription", "subscriptionId": SUBSCRIPTION}
    export = json.loads((ROOT / "samples" / "sample-resource-graph.json").read_text(encoding="utf-8"))
    added = await call(
        "evidence_ingest",
        kind="arg-export",
        evidenceClass="imported",
        payload=export,
        subject=subject,
        provenance={"sourceType": "upload", "artifactName": "inventory.json"},
    )
    made = subprocess.run(
        [NODE or "node", str(ROOT / "tests" / "unit" / "web" / "every-rule.mjs")],
        capture_output=True,
        check=True,
        encoding="utf-8",
        timeout=60,
    )
    saved = []
    for name, decision in json.loads(made.stdout).items():
        decision_id = (await call("adr_create", decision=decision))["decisionId"]
        await call("adr_accept", decisionId=decision_id, actorId=ACTOR)
        await call("drift_evaluate", decisionId=decision_id)
        record = await call("adr_get", decisionId=decision_id)
        drift = await call("drift_list", decisionId=decision_id, latestOnly=True, limit=200)
        saved.append({"name": name, "sent": decision, "decision": record, "drift": drift})
    return {
        "saved": saved,
        "files": [(await call("evidence_get", evidenceId=added["evidenceId"]))["evidence"]],
        "detectors": (await call("detector_list"))["detectors"],
    }


@pytest.mark.skipif(NODE is None and not os.environ.get("CI"), reason="needs Node.js")
def test_the_pages_own_code(tmp_path):
    logs.configure(silent=True)
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(asyncio.run(_answers())), encoding="utf-8")
    run = subprocess.run(
        [NODE or "node", "--test", *map(str, sorted((ROOT / "tests" / "unit" / "web").glob("*.test.mjs")))],
        env={**os.environ, "CC_ANSWERS": str(answers)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
