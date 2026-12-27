from __future__ import annotations

from datetime import timedelta

import pytest
from cloud_crawler_core.drift import evaluate_decision
from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import InMemoryLedger, NotFound
from cloud_crawler_core.models import (
    Approval,
    ApprovalDecision,
    ContradictionResolution,
    EvidenceClass,
    EvidenceKind,
    ProposalStatus,
    ScopeKind,
    SourceProvenance,
    SourceType,
    Subject,
)
from cloud_crawler_core.report import NOT_AN_AUDIT, bundle


def test_ledger_round_trip_and_contradiction_merge(decision, sample_export, now):
    ledger = InMemoryLedger()
    ledger.add_decision(decision)
    assert ledger.get_decision(decision.decisionId) is decision
    with pytest.raises(NotFound):
        ledger.get_decision("dec_missing")
    record = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=sample_export,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=now,
    )
    ledger.add_evidence(record)
    assert ledger.get_evidence(record.evidenceId) is record
    with pytest.raises(NotFound):
        ledger.get_evidence("ev_missing")
    first = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=now), now=now))
    later = now + timedelta(hours=1)
    second = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=later), now=later))
    assert {c.contradictionId for c in first.contradictions} == {c.contradictionId for c in second.contradictions}
    assert all(c.firstSeenAt == now and c.lastSeenAt == later for c in second.contradictions)
    assert len(ledger.open_contradictions(decision.decisionId)) == 2
    assert len(ledger.findings_for(decision.decisionId)) == len(first.findings) + len(second.findings)
    # the open proposal is brought up to date, not opened a second time
    assert [p.proposalId for p in ledger.open_proposals()] == [p.proposalId for p in second.proposals]
    assert [p.proposalId for p in second.proposals] == [p.proposalId for p in first.proposals]
    assert all(p.createdAt == now for p in second.proposals)
    assert ledger.evidence_for(decision, now=now + timedelta(days=8)) == []
    approval = Approval(
        approvalId=new_id("approval"),
        proposalId=first.proposals[0].proposalId,
        decision=ApprovalDecision.APPROVE,
        actorId="sha256:x",
        at=later,
        evidenceSnapshotHash="sha256:y",
    )
    assert ledger.add_approval(approval) is approval
    # once a person has answered, a claim that is still contradicted asks again; a proposal handed in is never replaced
    answered = first.proposals[0].model_copy(update={"status": ProposalStatus.REJECTED})
    ledger.update_proposal(answered)
    handed_in = first.proposals[0].model_copy(update={"proposalId": new_id("proposal"), "title": "written by a person"})
    ledger.proposals[handed_in.proposalId] = handed_in
    third = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=later), now=later))
    assert third.proposals[0].proposalId not in {answered.proposalId, handed_in.proposalId}
    assert (
        ledger.get_proposal(answered.proposalId) == answered and ledger.get_proposal(handed_in.proposalId) == handed_in
    )


def test_a_supported_re_evaluation_closes_the_open_contradiction(decision, sample_export, now):
    ledger = InMemoryLedger()
    ledger.add_decision(decision)
    broken = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=sample_export,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=now,
    )
    ledger.add_evidence(broken)
    first = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=now), now=now))
    sql = next(c for c in first.contradictions if c.resourceId.endswith("/hcw-sample-sql-01"))
    # the owner fixes the database: a later export shows it zone redundant
    fixed_export = {**sample_export, "data": [dict(r) for r in sample_export["data"]]}
    for row in fixed_export["data"]:
        if row["name"] == "hcw-sample-sql-01":
            row["properties"] = {**row["properties"], "zoneRedundant": True}
    later = now + timedelta(hours=1)
    ledger.add_evidence(
        ingest(
            kind=EvidenceKind.ARG_EXPORT,
            evidence_class=EvidenceClass.IMPORTED,
            payload=fixed_export,
            subject=Subject(scope=ScopeKind.SUBSCRIPTION),
            provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
            authenticated=False,
            now=later,
        )
    )
    second = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=later), now=later))
    assert {f.resourceId: f.verdict.value for f in second.findings if f.resourceId.endswith("/hcw-sample-sql-01")} == {
        sql.resourceId: "supported"
    }
    closed = ledger.contradictions[sql.contradictionId]
    assert closed.resolvedAt == later and closed.resolution is ContradictionResolution.FIXED
    assert {c.resourceId for c in ledger.open_contradictions(decision.decisionId)} == {
        c.resourceId for c in second.contradictions
    }
    assert all(c.resourceId.endswith("/hcw-sample-cosmos-prod-01") for c in second.contradictions)


def test_bundle_contents(decision, sample_export, now):
    record = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=sample_export,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=now,
    )
    result = evaluate_decision(decision, [record], now=now)
    files = bundle(decision, result)
    assert set(files) == {"report.md", "report.json", "NOT-AN-AUDIT.md"}
    assert files["NOT-AN-AUDIT.md"] == NOT_AN_AUDIT
    assert "| contradicted |" in files["report.md"] and "hcw-sample-sql-01" in files["report.md"]
    assert "Claim contradicted" in files["report.md"]
    assert '"engine"' in files["report.json"] and decision.decisionId in files["report.json"]
    empty = bundle(decision, evaluate_decision(decision, [], now=now))
    assert "n/a" in empty["report.md"] and "Review proposals" not in empty["report.md"]
