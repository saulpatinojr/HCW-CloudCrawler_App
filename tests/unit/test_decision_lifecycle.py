"""Replacing and retiring decisions, the history of their checks, the report and the list of rule kinds, as tools."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from cloud_crawler_core.detectors import DETECTORS, Detector
from cloud_crawler_core.ledger import InMemoryLedger
from mcp.client import Client

from cloud_crawler_appliance.mcp_server import build_mcp_server
from cloud_crawler_appliance.security import logging as logs

ACTOR = "00000000-0000-0000-0000-000000000012"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def run(sample_export, wave_one_decision) -> Callable[[Callable[..., Coroutine[Any, Any, None]]], None]:
    """Run `body(call, create, ledger)`: `call` answers structured content or `{"error": text}`, `create` makes the
    wave-one decision (with changes) and gives its id. The sample export is in the ledger."""
    logs.configure(silent=True)

    def _run(body) -> None:
        async def main() -> None:
            ledger = InMemoryLedger()
            async with Client(build_mcp_server(ledger)) as client:

                async def call(tool: str, **args: Any) -> Any:
                    result = await client.call_tool(tool, args)
                    if result.is_error:
                        return {"error": "".join(getattr(c, "text", "") for c in result.content)}
                    return result.structured_content

                async def create(**changes: Any) -> str:
                    return (await call("adr_create", decision={**wave_one_decision, **changes}))["decisionId"]

                await call(
                    "evidence_ingest",
                    kind="arg-export",
                    evidenceClass="imported",
                    payload=sample_export,
                    subject={"scope": "subscription", "subscriptionId": SUBSCRIPTION},
                    provenance={"sourceType": "upload"},
                )
                await body(call, create, ledger)

        asyncio.run(main())

    yield _run
    logs.configure(silent=False)


def assert_closed(ledger: InMemoryLedger, decision_id: str) -> None:
    """Nothing about the decision waits for an answer, and the records say why."""
    mine = [c for c in ledger.contradictions.values() if c.decisionId == decision_id]
    assert mine and {c.resolution.value for c in mine} == {"decision-changed"}
    reviews = ledger.list_proposals(decision_id)
    assert reviews and {p.status.value for p in reviews} == {"expired"}


def test_a_replacement_takes_over_on_the_day_it_is_accepted(run):
    async def body(call, create, ledger):
        old, bystander = await create(), await create()
        await call("adr_accept", decisionId=old, actorId=ACTOR)
        for each in (old, bystander):
            await call("drift_evaluate", decisionId=each)
        open_before = (await call("contradiction_list", decisionId=bystander))["total"]
        new = await create(supersedes=[old])
        # until then the old one stays in force
        assert (await call("adr_get", decisionId=old))["status"] == "accepted"
        assert (await call("contradiction_list", decisionId=old))["total"] == 7
        assert "result" in await call("drift_evaluate", decisionId=old)

        accepted = await call("adr_accept", decisionId=new, actorId=ACTOR)
        record = await call("adr_get", decisionId=old)
        assert (record["status"], record["supersededBy"], record["version"]) == ("superseded", new, 3)
        assert (await call("adr_get", decisionId=new))["supersedes"] == [old]
        assert_closed(ledger, old)
        assert (await call("contradiction_list", decisionId=old))["total"] == 0
        assert (await call("contradiction_list", decisionId=bystander))["total"] == open_before == 7
        assert (await call("review_list", decisionId=bystander))["total"] == 5
        review = ledger.list_proposals(old)[0].proposalId
        late = await call("review_decide", proposalId=review, decision="approve", actorId=ACTOR)
        assert "invalid_state" in late["error"]
        # out of use for good: not checked, not accepted again; accepting the new one twice changes nothing
        assert "invalid_state" in (await call("drift_evaluate", decisionId=old))["error"]
        assert "invalid_state" in (await call("adr_accept", decisionId=old, actorId=ACTOR))["error"]
        assert await call("adr_accept", decisionId=new, actorId=ACTOR) == accepted
        assert (await call("adr_get", decisionId=old))["version"] == 3
        # a second replacement of the same decision does not take it from the first
        await call("adr_accept", decisionId=await create(supersedes=[old]), actorId=ACTOR)
        assert (await call("adr_get", decisionId=old))["supersededBy"] == new

    run(body)


def test_a_replacement_of_something_unknown_is_refused(run, wave_one_decision):
    async def body(call, create, ledger):
        old = await create()
        refused = await call("adr_create", decision={**wave_one_decision, "supersedes": [old, "dec_missing"]})
        assert "not_found" in refused["error"] and "dec_missing" not in refused["error"]
        many = await call("adr_create", decision={**wave_one_decision, "supersedes": [old] * 21})
        assert "error" in many
        assert len(ledger.decisions) == 1  # nothing was stored

    run(body)


@pytest.mark.parametrize(("accept", "status"), [(True, "deprecated"), (False, "rejected")])
def test_retiring_a_decision_is_a_persons_act_and_happens_once(run, accept, status):
    async def body(call, create, ledger):
        decision = await create()
        if accept:
            await call("adr_accept", decisionId=decision, actorId=ACTOR)
        await call("drift_evaluate", decisionId=decision)
        retired = await call("adr_retire", decisionId=decision, actorId=ACTOR)
        assert retired == {"decisionId": decision, "version": 3 if accept else 2, "status": status}
        assert_closed(ledger, decision)
        assert ACTOR not in json.dumps(await call("adr_get", decisionId=decision))
        assert status in (await call("adr_retire", decisionId=decision, actorId=ACTOR))["error"]
        assert "invalid_state" in (await call("drift_evaluate", decisionId=decision))["error"]
        assert (await call("drift_history", decisionId=decision))["total"] == 1  # kept, and still readable
        assert set((await call("report_bundle", decisionId=decision))["files"]) >= {"report.md", "findings.csv"}

    run(body)


def test_nobody_retires_a_decision_without_saying_who_or_which(run):
    async def body(call, create, ledger):
        decision = await create()
        assert "actorId is required" in (await call("adr_retire", decisionId=decision, actorId=" "))["error"]
        assert "actorId is required" in (await call("adr_retire", decisionId=decision))["error"]
        assert "not_found" in (await call("adr_retire", decisionId="dec_missing", actorId=ACTOR))["error"]
        assert (await call("adr_get", decisionId=decision))["status"] == "draft"

    run(body)


@pytest.mark.parametrize("silent", [True, False])
def test_retiring_passes_the_log_guard(run, capsys, silent):
    async def body(call, create, ledger):
        decision = await create()
        logs.configure(silent=silent)
        assert "error" not in await call("adr_retire", decisionId=decision, actorId=ACTOR)
        written = capsys.readouterr().err
        assert decision not in written and ACTOR not in written
        assert ("decision_retired" in written) is not silent

    run(body)


def test_drift_history_is_oldest_first_and_the_limit_keeps_the_newest(run):
    async def body(call, create, ledger):
        decision = await create()
        assert await call("drift_history", decisionId=decision) == {
            "decisionId": decision,
            "evaluations": [],
            "total": 0,
        }
        summaries = [(await call("drift_evaluate", decisionId=decision))["result"]["summary"] for _ in range(3)]
        everything = await call("drift_history", decisionId=decision)
        times = [e["evaluatedAt"] for e in everything["evaluations"]]
        assert everything["total"] == 3 and times == sorted(times)
        assert [e["summary"] for e in everything["evaluations"]] == summaries
        newest = await call("drift_history", decisionId=decision, limit=1)
        assert newest["total"] == 3 and newest["evaluations"] == everything["evaluations"][-1:]
        assert len((await call("drift_history", decisionId=decision, limit=0))["evaluations"]) == 1
        assert "not_found" in (await call("drift_history", decisionId="dec_missing"))["error"]

    run(body)


def test_report_bundle_is_the_last_evaluation_and_needs_one(run):
    async def body(call, create, ledger):
        decision = await create()
        assert "invalid_state" in (await call("report_bundle", decisionId=decision))["error"]
        assert "not_found" in (await call("report_bundle", decisionId="dec_missing"))["error"]
        await call("drift_evaluate", decisionId=decision)
        last = (await call("drift_evaluate", decisionId=decision))["result"]
        report = await call("report_bundle", decisionId=decision)
        files = report["files"]
        assert set(files) == {"report.md", "report.json", "findings.csv", "NOT-AN-AUDIT.md"}
        assert report["evaluatedAt"] == last["evaluatedAt"] and "not an audit" in files["NOT-AN-AUDIT.md"].lower()
        result = json.loads(files["report.json"])["result"]
        assert result["summary"] == last["summary"] and len(result["findings"]) == 78  # one evaluation, not both
        assert {p["proposalId"] for p in result["proposals"]} == {p["proposalId"] for p in last["proposals"]}
        assert files["findings.csv"].count("\r\n") == 79

    run(body)


def test_detector_list_names_the_parameters_the_older_detectors_read(run):
    async def body(call, create, ledger):
        listed = {d["detectorId"]: set(d["parameters"]) for d in (await call("detector_list"))["detectors"]}
        assert listed["managed-identity"] == {"identityType"}
        assert listed["zone-redundancy"] == {"minimumZones", "instanceSet"}

    run(body)


def test_detector_list_describes_every_detector(run):
    async def body(call, create, ledger):
        listed = {d["detectorId"]: d for d in (await call("detector_list"))["detectors"]}
        assert set(listed) == set(DETECTORS)
        for name, detector in DETECTORS.items():
            shown = listed[name]
            assert shown["question"] == detector.question != ""
            assert shown["parameters"] == list(detector.parameters)
            if isinstance(detector, Detector):
                assert shown["resourceTypes"] == list(detector.resource_types) != []
                assert (shown["readsAzure"], shown["compares"]) == (detector.from_list, detector.valued)
        # what a collection run can answer without an uploaded export
        assert {name for name, d in listed.items() if d["readsAzure"]} == {
            "advisor-findings",
            "retirement-exposure",
            "policy-assignment-present",
            "region-allowed",
            "type-allowed",
            "name-pattern",
        }
        assert listed["name-pattern"]["parameters"] == ["patterns"] and listed["tag-required"]["parameters"] == ["tag"]

    run(body)
