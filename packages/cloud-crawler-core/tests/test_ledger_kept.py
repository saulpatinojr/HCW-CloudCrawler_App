"""Keeping a ledger: `dump` and `load` carry everything or refuse, and `prune` drops only what says nothing any more."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta

import pytest
from cloud_crawler_core.drift import evaluate_decision
from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import KEEP_EXPIRED_EVIDENCE, LEDGER_SCHEMA, TABLES, InMemoryLedger
from cloud_crawler_core.models import (
    Approval,
    ApprovalDecision,
    EvidenceClass,
    EvidenceKind,
    ProposalKind,
    ProposalStatus,
    ReviewProposal,
    ScopeKind,
    SourceProvenance,
    SourceType,
    Subject,
)


def add_export(ledger: InMemoryLedger, payload: dict, at: datetime) -> str:
    record = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=at,
    )
    ledger.add_evidence(record)
    return record.evidenceId


def evaluate(ledger: InMemoryLedger, decision, at: datetime):
    return ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=at), now=at))


@pytest.fixture
def full(decision, sample_export, now) -> InMemoryLedger:
    """A ledger with something in every table."""
    ledger = InMemoryLedger()
    ledger.add_decision(decision)
    add_export(ledger, sample_export, now)
    [proposal] = evaluate(ledger, decision, now).proposals
    ledger.add_approval(
        Approval(
            approvalId=new_id("approval"),
            proposalId=proposal.proposalId,
            decision=ApprovalDecision.REJECT,
            actorId="sha256:x",
            at=now,
            evidenceSnapshotHash="sha256:y",
        )
    )
    assert all(getattr(ledger, name) for name, _, _ in TABLES) and ledger._evaluated_proposals
    return ledger


def test_what_is_dumped_loads_as_the_same_ledger_and_goes_on_working(full, decision, now):
    text = json.dumps(full.dump())
    again = InMemoryLedger()
    again.load(json.loads(text))
    assert json.dumps(again.dump()) == text
    for name, _, _ in TABLES:
        assert getattr(again, name) == getattr(full, name), name
    # the open proposal is still known as one the engine wrote, so a later check updates it instead of asking twice
    later = evaluate(again, again.get_decision(decision.decisionId), now + timedelta(hours=1))
    assert [p.proposalId for p in later.proposals] == list(full.proposals)


def test_every_table_of_the_ledger_is_dumped():
    ledger = InMemoryLedger()
    names = {name for name, _, _ in TABLES}
    assert {name for name in vars(ledger) if not name.startswith("_")} == names, "a new table needs a row in TABLES"
    assert ledger.dump() == {"schemaVersion": LEDGER_SCHEMA, "evaluatedProposals": [], **{name: {} for name in names}}


@pytest.mark.parametrize(
    "spoil",
    [
        lambda d: d.update(schemaVersion="999"),
        lambda d: d.pop("schemaVersion"),
        lambda d: d.pop("approvals"),
        lambda d: d.update(surprise={}),
        lambda d: next(iter(d["decisions"].values())).update(surprise="do-not-repeat-me"),
        lambda d: next(iter(d["evidence"].values())).pop("retrievedAt"),
        lambda d: next(iter(d["findings"].values())).update(verdict="do-not-repeat-me"),
        lambda d: d.update(proposals=[]),
        lambda d: d.update(evaluatedProposals=[{}]),
    ],
)
def test_anything_wrong_is_refused_and_leaves_the_ledger_as_it_was(full, spoil):
    before = json.dumps(full.dump())
    data = copy.deepcopy(full.dump())
    spoil(data)
    with pytest.raises(ValueError) as raised:
        full.load(data)
    assert json.dumps(full.dump()) == before
    assert "do-not-repeat-me" not in str(raised.value) and raised.value.__cause__ is None


@pytest.mark.parametrize("data", [None, [], "1", {}])
def test_what_is_not_a_ledger_at_all_is_refused(data):
    with pytest.raises(ValueError, match="version"):
        InMemoryLedger().load(data)


def test_pruning_keeps_the_last_two_evaluations_of_each_decision(decision, sample_export, now):
    ledger = InMemoryLedger()
    other_id = new_id("decision")
    claims = [c.model_copy(update={"decisionId": other_id}) for c in decision.claims]
    other = decision.model_copy(update={"decisionId": other_id, "claims": claims})
    ledger.add_decision(decision)
    ledger.add_decision(other)
    add_export(ledger, sample_export, now)
    evaluate(ledger, other, now)
    times = [now + timedelta(hours=n) for n in range(4)]
    for at in times:
        evaluate(ledger, decision, at)
    ledger.prune(times[-1])
    assert {f.evaluatedAt for f in ledger.findings_for(decision.decisionId)} == set(times[-2:])
    assert {f.evaluatedAt for f in ledger.findings_for(other.decisionId)} == {now}


def test_pruning_drops_only_evidence_that_expired_a_week_ago_and_that_nothing_open_cites(decision, sample_export, now):
    ledger = InMemoryLedger()
    ledger.add_decision(decision)
    cited = add_export(ledger, sample_export, now)
    loose = add_export(ledger, {**sample_export, "data": []}, now)
    result = evaluate(ledger, decision, now)
    assert any(cited in f.evidenceIds for f in result.findings)
    for finding in list(ledger.findings.values()):  # so that `loose` is cited by nothing
        ledger.findings[finding.findingId] = finding.model_copy(update={"evidenceIds": [cited]})
    for table in (ledger.contradictions, ledger.proposals):
        for key, record in table.items():
            table[key] = record.model_copy(update={"evidenceIds": [cited]})
    expired = ledger.get_evidence(loose).expiresAt
    ledger.prune(expired + KEEP_EXPIRED_EVIDENCE)
    assert set(ledger.evidence) == {cited, loose}, "a week is not over yet"
    much_later = expired + KEEP_EXPIRED_EVIDENCE + timedelta(seconds=1)
    ledger.prune(much_later)
    assert set(ledger.evidence) == {cited}

    # each of the three keeps it alone, and once none does, it goes
    ledger.findings.clear()
    ledger.contradictions.clear()
    ledger.prune(much_later)
    assert set(ledger.evidence) == {cited}, "an open proposal cites it"
    [proposal] = ledger.open_proposals()
    ledger.update_proposal(proposal.model_copy(update={"status": ProposalStatus.REJECTED}))
    ledger.contradictions.update({c.contradictionId: c for c in result.contradictions})
    ledger.prune(much_later)
    assert set(ledger.evidence) == {cited}, "an open contradiction cites it"
    for contradiction in result.contradictions:
        ledger.contradictions[contradiction.contradictionId] = contradiction.model_copy(update={"resolvedAt": now})
    ledger.prune(much_later)
    assert ledger.evidence == {}
    # what people decided and answered always stays
    assert set(ledger.decisions) == {decision.decisionId} and ledger.contradictions and len(ledger.proposals) == 1


def test_pruning_a_full_ledger_at_once_changes_nothing(full, now):
    before = full.dump()
    full.prune(now)
    assert full.dump() == before


def test_a_reading_that_a_later_one_answered_again_goes_unless_something_cites_it(decision, now):
    ledger = InMemoryLedger()
    ledger.add_decision(decision)

    def read(hours: int, *, cut: bool = False) -> str:
        record = ingest(
            kind=EvidenceKind.AZURE_MCP_RESULT,
            evidence_class=EvidenceClass.OBSERVED,
            payload={"resources": [], "areResultsTruncated": cut},
            subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId="00000000-0000-0000-0000-000000000001"),
            provenance=SourceProvenance(sourceType=SourceType.AZURE_MCP, tool="group_resource_list"),
            authenticated=True,
            now=now + timedelta(hours=hours),
            collection_run_id=f"run_{hours}",
        )
        return ledger.add_evidence(record).evidenceId

    for hours in range(8 * 24):  # a week and a day of hourly readings
        newest = read(hours)
        ledger.prune(now + timedelta(hours=hours))
    assert set(ledger.evidence) == {newest}
    partial = read(200, cut=True)
    ledger.prune(now + timedelta(hours=200))
    assert set(ledger.evidence) == {newest, partial}, "one that was cut short replaces nothing"
    export = add_export(ledger, {"data": []}, now)
    [proposal] = [
        ReviewProposal(
            proposalId=new_id("proposal"),
            kind=ProposalKind.CONTRADICTION,
            decisionId=decision.decisionId,
            evidenceIds=[newest],
            title="t",
            rationale="r",
            status=ProposalStatus.APPROVED,
            createdAt=now,
        )
    ]
    ledger.proposals[proposal.proposalId] = proposal
    last = read(201)
    ledger.prune(now + timedelta(hours=201), keep_expired=timedelta(days=60))
    assert set(ledger.evidence) == {newest, export, last}, "what an answer was given on stays as long as before"
