from __future__ import annotations

import csv
import io
import re
from datetime import timedelta

import pytest
from cloud_crawler_core.drift import evaluate_decision
from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import KEPT_EVALUATIONS, InMemoryLedger, NotFound
from cloud_crawler_core.models import (
    Approval,
    ApprovalDecision,
    ContradictionResolution,
    DecisionStatus,
    EvidenceClass,
    EvidenceKind,
    ProposalStatus,
    ScopeKind,
    SourceProvenance,
    SourceType,
    Subject,
)
from cloud_crawler_core.report import NOT_AN_AUDIT, bundle
from core_fixtures import make_decision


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
    assert set(files) == {"report.md", "report.json", "findings.csv", "NOT-AN-AUDIT.md"}
    assert files["NOT-AN-AUDIT.md"] == NOT_AN_AUDIT
    assert "| contradicted |" in files["report.md"] and "hcw-sample-sql-01" in files["report.md"]
    assert "Claim contradicted" in files["report.md"]
    assert '"engine"' in files["report.json"] and decision.decisionId in files["report.json"]
    empty = bundle(decision, evaluate_decision(decision, [], now=now))
    assert "n/a" in empty["report.md"] and "Review proposals" not in empty["report.md"]


def exported(sample_export, now):
    return ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=sample_export,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=now,
    )


def test_closing_a_decision_closes_what_was_open_because_of_it_and_nothing_else(decision, sample_export, now):
    ledger, other = InMemoryLedger(), make_decision()
    record = ledger.add_evidence(exported(sample_export, now))
    for each in (decision, other):
        ledger.add_decision(each)
        ledger.record(evaluate_decision(each, [record], now=now))
    [answered] = [p for p in ledger.open_proposals(decision.decisionId)]
    ledger.update_proposal(answered.model_copy(update={"status": ProposalStatus.APPROVED}))
    waiting = answered.model_copy(update={"proposalId": new_id("proposal")})
    ledger.proposals[waiting.proposalId] = waiting
    later = now + timedelta(hours=1)
    closed = ledger.close_decision(
        decision.decisionId, DecisionStatus.SUPERSEDED, now=later, superseded_by=other.decisionId
    )
    assert closed is ledger.get_decision(decision.decisionId)
    assert (closed.status, closed.version) == (DecisionStatus.SUPERSEDED, decision.version + 1)
    assert closed.supersededBy == other.decisionId and closed.claims == decision.claims
    mine = [c for c in ledger.contradictions.values() if c.decisionId == decision.decisionId]
    assert len(mine) == 2 and all(c.resolvedAt == later for c in mine)
    assert {c.resolution for c in mine} == {ContradictionResolution.DECISION_CHANGED}
    assert ledger.get_proposal(waiting.proposalId).status is ProposalStatus.EXPIRED
    assert ledger.get_proposal(answered.proposalId).status is ProposalStatus.APPROVED  # a person's answer stands
    assert len(ledger.open_contradictions(other.decisionId)) == 2 and len(ledger.open_proposals(other.decisionId)) == 1
    assert ledger.findings_for(decision.decisionId)  # what was found is kept
    with pytest.raises(NotFound):
        ledger.close_decision("dec_missing", DecisionStatus.REJECTED, now=later)


def test_past_evaluations_are_kept_oldest_first_up_to_a_limit(decision, now):
    ledger, other = InMemoryLedger(), make_decision()
    for hour in range(KEPT_EVALUATIONS + 2):
        ledger.record(evaluate_decision(decision, [], now=now + timedelta(hours=hour)))
    ledger.record(evaluate_decision(other, [], now=now))
    kept = ledger.evaluations[decision.decisionId]
    assert [e.evaluatedAt for e in kept] == [now + timedelta(hours=h) for h in range(2, KEPT_EVALUATIONS + 2)]
    assert kept[0].summary.unknown == 1 and kept[0].summary.score is None
    assert len(ledger.evaluations[other.decisionId]) == 1  # each decision has its own limit


def findings_csv(decision, result) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(bundle(decision, result)["findings.csv"], newline="")))


def test_findings_csv_has_a_row_for_each_finding(decision, sample_export, now):
    result = evaluate_decision(decision, [exported(sample_export, now)], now=now)
    rows = findings_csv(decision, result)
    assert [(r["verdict"], r["resource"]) for r in rows] == [(f.verdict.value, f.resourceId) for f in result.findings]
    assert {r["severity"] for r in rows} == {"critical"} and {r["checked"] for r in rows} == {now.isoformat()}
    sql = next(r for r in rows if r["resource"].endswith("/hcw-sample-sql-01"))
    assert (sql["observed"], sql["expected"]) == (
        '{"reading": false, "zoneRedundant": false}',
        '{"zoneRedundant": true}',
    )
    [nothing] = findings_csv(decision, evaluate_decision(decision, [], now=now))
    assert nothing["resource"] == "" and nothing["reason"].startswith("no usable evidence")


@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_findings_csv_never_starts_a_cell_with_a_formula(decision, now, start):
    text = f'{start}HYPERLINK("https://example.test","x")'
    result = evaluate_decision(decision, [], now=now)
    result.findings[0].resourceId = result.findings[0].unknownReason = text
    named = decision.model_copy(update={"claims": [decision.claims[0].model_copy(update={"statement": text})]})
    [row] = findings_csv(named, result)
    assert row["resource"] == row["reason"] == row["rule"] == f"'{text}"


@pytest.mark.parametrize(
    ("name", "written"),
    [
        ("a;=1+1", "a;'=1+1"),
        ('b;"=1+1;c', "b;\"'=1+1;c"),
        ('d;""\t=1', "d;\"\"'\t'=1"),
        ("i\t=1", "i\t'=1"),
        ("e\n+1", "e\n'+1"),
        ("f\r\n@x", "f\r\n'@x"),
        ("g;-1;=2", "g;'-1;'=2"),
        ("\r=3", "'\r'=3"),
        ('h\n""=4', 'h\n""\'=4'),
        ("=5;=6", "'=5;'=6"),
        ("one; two-three = four; größe\nfive", "one; two-three = four; größe\nfive"),
    ],
)
def test_findings_csv_has_no_formula_for_a_spreadsheet_that_separates_with_semicolons(decision, now, name, written):
    # Such a program starts a cell after every semicolon and line break, and drops the quotes in front of it.
    claim = decision.claims[0].model_copy(update={"statement": name})
    named = decision.model_copy(update={"claims": [claim]})
    result = evaluate_decision(decision, [], now=now)
    result.findings[0].observed = result.findings[0].expected = {"name": "x;=1"}
    text = bundle(named, result)["findings.csv"]
    [row] = csv.DictReader(io.StringIO(text, newline=""))
    assert row["rule"] == written and row["observed"] == row["expected"] == '{"name": "x;\'=1"}'
    read_with_semicolons = [cell for line in csv.reader(io.StringIO(text, newline=""), delimiter=";") for cell in line]
    split_everywhere = [part.lstrip('"') for part in re.split(r"[;\t\r\n]", text)]
    assert not [c for c in read_with_semicolons + split_everywhere if c.startswith(("=", "+", "-", "@", "\t"))]


def test_findings_csv_keeps_commas_quotes_and_line_ends_inside_one_cell(decision, now):
    text = 'one, "two"\nthree\r\nfour'
    result = evaluate_decision(decision, [], now=now)
    result.findings[0].resourceId = text
    [row] = findings_csv(decision, result)
    assert row["resource"] == text and None not in row  # no cell spilled over
    # a finding whose claim is gone is still a row, under the claim's id
    [orphan] = findings_csv(decision.model_copy(update={"claims": []}), result)
    assert orphan["rule"] == decision.claims[0].claimId and orphan["severity"] == ""


def test_what_a_person_declined_is_not_asked_again_until_something_new_breaks(decision, sample_export, now):
    ledger = InMemoryLedger()
    ledger.add_decision(decision)

    def check(hours: int, *, fixed: tuple[str, ...] = (), weak: tuple[str, ...] = ()) -> list[str]:
        at = now + timedelta(hours=hours)
        data = [dict(r) for r in sample_export["data"]]
        for row in data:
            if row["name"] in fixed + weak:
                zones, sku = row["name"] in fixed, {"name": "Standard_ZRS" if row["name"] in fixed else "Standard_LRS"}
                row["properties"] = {**row.get("properties", {}), "zoneRedundant": zones}
                row["sku"] = {**(row.get("sku") or {}), **(sku if "storage" in row["type"].lower() else {})}
        ledger.add_evidence(
            ingest(
                kind=EvidenceKind.ARG_EXPORT,
                evidence_class=EvidenceClass.IMPORTED,
                payload={**sample_export, "data": data},
                subject=Subject(scope=ScopeKind.SUBSCRIPTION),
                provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
                authenticated=False,
                now=at,
            )
        )
        result = ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=at), now=at))
        assert result.summary.contradicted or set(fixed) >= {"hcw-sample-sql-01"}  # the verdict never changes for it
        return [p.proposalId for p in result.proposals]

    [asked] = check(0)
    ledger.update_proposal(ledger.get_proposal(asked).model_copy(update={"status": ProposalStatus.REJECTED}))
    ledger.add_approval(
        Approval(
            approvalId=new_id("approval"),
            proposalId=asked,
            decision=ApprovalDecision.REJECT,
            actorId="sha256:x",
            at=now + timedelta(minutes=30),
            evidenceSnapshotHash="sha256:y",
        )
    )
    assert check(1) == [] and ledger.open_proposals() == []
    [new] = check(2, weak=("hcwsamplestprod01",))  # another resource broke
    assert new != asked
    ledger.update_proposal(ledger.get_proposal(new).model_copy(update={"status": ProposalStatus.EXPIRED}))
    assert check(3) == []
    check(4, fixed=("hcw-sample-sql-01",))
    assert len(check(5)) == 1  # what was declined was fixed, and broke again
