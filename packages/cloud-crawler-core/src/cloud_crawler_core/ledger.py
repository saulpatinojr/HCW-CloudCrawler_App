"""An in-memory ledger: decisions, evidence, findings, contradictions, proposals and approvals, append-only except
for contradiction and proposal state. Both editions use it. It reads and writes nothing itself: `dump` gives its whole
content as plain JSON data and `load` takes it back, so an edition can keep it wherever it likes; `prune` keeps it from
growing without end."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, TypeAdapter

from cloud_crawler_core.detectors.azure_observations import current_records
from cloud_crawler_core.drift import deleted_since, still_read
from cloud_crawler_core.models import (
    Approval,
    ApprovalDecision,
    Contradiction,
    ContradictionResolution,
    DecisionRecord,
    DecisionStatus,
    DriftFinding,
    DriftResult,
    Evaluation,
    Evidence,
    EvidenceKind,
    ProposalStatus,
    ReviewProposal,
    Verdict,
)

KEPT_EVALUATIONS = 400  # for each decision: a year of daily checks


def contradiction_key(claim_id: str, resource_id: str | None, observed: dict[str, Any]) -> tuple[str | None, ...]:
    """What makes two contradictions the same problem. Advisor can have several things to say about one resource."""
    what = observed.get("recommendationTypeId") or observed.get("retirementFeatureName")
    return claim_id, resource_id, None if what is None else str(what)


class NotFound(KeyError):
    """A record that is not in this ledger. Callers answer 404; the id never reaches a log."""


LEDGER_SCHEMA = "1"  # change it when a table is added or a stored shape changes, and teach `load` the older one
# What `dump` and `load` carry: the attribute, the model of its records, and whether each id holds a list of them.
TABLES: tuple[tuple[str, type[BaseModel], bool], ...] = (
    ("decisions", DecisionRecord, False),
    ("evidence", Evidence, False),
    ("findings", DriftFinding, False),
    ("contradictions", Contradiction, False),
    ("proposals", ReviewProposal, False),
    ("approvals", Approval, False),
    ("evaluations", Evaluation, True),
)
KEPT_FINDINGS = 2  # the checks of each decision whose findings `prune` leaves
KEEP_EXPIRED_EVIDENCE = timedelta(days=7)


class InMemoryLedger:
    def __init__(self) -> None:
        self.decisions: dict[str, DecisionRecord] = {}
        self.evidence: dict[str, Evidence] = {}
        self.findings: dict[str, DriftFinding] = {}
        self.contradictions: dict[str, Contradiction] = {}
        self.proposals: dict[str, ReviewProposal] = {}
        self.approvals: dict[str, Approval] = {}
        self.evaluations: dict[str, list[Evaluation]] = {}  # decision id -> its past checks, oldest first
        self._evaluated_proposals: set[str] = set()  # those `record` stored, as opposed to handed in

    # decisions
    def add_decision(self, decision: DecisionRecord) -> DecisionRecord:
        self.decisions[decision.decisionId] = decision
        return decision

    def get_decision(self, decision_id: str) -> DecisionRecord:
        try:
            return self.decisions[decision_id]
        except KeyError:
            raise NotFound(decision_id) from None

    def list_decisions(self, *, status: str | None = None) -> list[DecisionRecord]:
        return [d for d in self.decisions.values() if status is None or d.status.value == status]

    def update_decision(self, decision: DecisionRecord) -> DecisionRecord:
        """Replace a decision in place (status changes, supersession). The id must already be in the ledger."""
        self.get_decision(decision.decisionId)
        self.decisions[decision.decisionId] = decision
        return decision

    def close_decision(
        self, decision_id: str, status: DecisionStatus, *, now: datetime, superseded_by: str | None = None
    ) -> DecisionRecord:
        """Take a decision out of use. What was open because of it is closed too: nobody has to answer a review about
        a rule that no longer applies."""
        decision = self.get_decision(decision_id)
        closed = self.update_decision(
            decision.model_copy(
                update={"status": status, "version": decision.version + 1, "supersededBy": superseded_by}
            )
        )
        for contradiction in self.open_contradictions(decision_id):
            self.contradictions[contradiction.contradictionId] = contradiction.model_copy(
                update={"resolvedAt": now, "resolution": ContradictionResolution.DECISION_CHANGED}
            )
        for proposal in self.open_proposals(decision_id):
            self.update_proposal(proposal.model_copy(update={"status": ProposalStatus.EXPIRED}))
        return closed

    # evidence
    def add_evidence(self, evidence: Evidence) -> Evidence:
        self.evidence[evidence.evidenceId] = evidence
        return evidence

    def get_evidence(self, evidence_id: str) -> Evidence:
        try:
            return self.evidence[evidence_id]
        except KeyError:
            raise NotFound(evidence_id) from None

    def list_evidence(self, *, kind: str | None = None, evidence_class: str | None = None) -> list[Evidence]:
        return [
            e
            for e in self.evidence.values()
            if (kind is None or e.kind.value == kind)
            and (evidence_class is None or e.evidenceClass.value == evidence_class)
        ]

    def evidence_for(self, decision: DecisionRecord, *, now: datetime | None = None) -> list[Evidence]:
        """Every record not yet expired. Scope filtering happens in the drift engine, resource by resource."""
        records = list(self.evidence.values())
        if now is not None:
            records = [e for e in records if e.expiresAt is None or e.expiresAt > now]
        return records

    # drift
    def record(self, result: DriftResult) -> DriftResult:
        """Keep every finding; merge contradictions by `contradiction_key` so firstSeenAt survives re-evaluation; close
        an open contradiction as `fixed` when the same claim and resource now evaluate `supported`, when a later whole
        list shows that the resource is gone, or when the claim was answered in full and no longer finds it (a
        recommendation that went away, a resource now outside the scope), unless the
        verdict rests on Terraform plans alone or cites a record the ledger does not hold. A proposal still open from an
        earlier evaluation of the same claim is brought up to date, not opened a second time, and one a person declined
        is not asked again while nothing new contradicts the claim."""
        for finding in result.findings:
            self.findings[finding.findingId] = finding
        past = self.evaluations.setdefault(result.decisionId, [])
        past.append(Evaluation(evaluatedAt=result.evaluatedAt, summary=result.summary))
        del past[:-KEPT_EVALUATIONS]
        existing = {
            contradiction_key(c.claimId, c.resourceId, c.observed): c
            for c in self.open_contradictions(result.decisionId)
        }
        fixed = {
            contradiction_key(f.claimId, f.resourceId, f.observed)
            for f in result.findings
            if f.verdict is Verdict.SUPPORTED and not self._cannot_show_observed(f)
        }
        # A claim that left nothing unknown would have found the problem again, if what showed it still counts.
        doubtful = {f.claimId for f in result.findings if f.verdict is Verdict.UNKNOWN or self._cannot_show_observed(f)}
        in_full = {f.claimId for f in result.findings} - doubtful
        seen = {contradiction_key(c.claimId, c.resourceId, c.observed) for c in result.contradictions}
        decision, evidence = self.decisions.get(result.decisionId), list(self.evidence.values())
        for key, previous in list(existing.items()):
            if key in seen:
                continue
            answered = previous.claimId in in_full and decision is not None
            if (
                key in fixed
                or deleted_since(previous, evidence)
                or (answered and still_read(decision, previous, evidence, result.evaluatedAt))
            ):
                del existing[key]
                self.contradictions[previous.contradictionId] = previous.model_copy(
                    update={"resolvedAt": result.evaluatedAt, "resolution": ContradictionResolution.FIXED}
                )
        merged: list[Contradiction] = []
        for contradiction in result.contradictions:
            key = contradiction_key(contradiction.claimId, contradiction.resourceId, contradiction.observed)
            if key in existing:
                previous = existing[key]
                updated = previous.model_copy(
                    update={
                        "lastSeenAt": contradiction.lastSeenAt,
                        "observed": contradiction.observed,
                        "evidenceIds": contradiction.evidenceIds,
                    }
                )
                self.contradictions[previous.contradictionId] = updated
                merged.append(updated)
            else:
                self.contradictions[contradiction.contradictionId] = contradiction
                merged.append(contradiction)
        waiting = {
            (p.decisionId, p.kind, tuple(p.claimIds)): p
            for p in self.open_proposals(result.decisionId)
            if p.proposalId in self._evaluated_proposals
        }
        proposals: list[ReviewProposal] = []
        for proposal in result.proposals:
            previous = waiting.get((proposal.decisionId, proposal.kind, tuple(proposal.claimIds)))
            if self._accepted_as_it_is(proposal, merged):
                if previous is not None:  # another copy of the program asked it too, before the answer reached it
                    self.update_proposal(previous.model_copy(update={"status": ProposalStatus.EXPIRED}))
                continue
            if previous is not None:
                proposal = proposal.model_copy(
                    update={"proposalId": previous.proposalId, "createdAt": previous.createdAt}
                )
            self.proposals[proposal.proposalId] = proposal
            self._evaluated_proposals.add(proposal.proposalId)
            proposals.append(proposal)
        return result.model_copy(update={"contradictions": merged, "proposals": proposals})

    def _cannot_show_observed(self, finding: DriftFinding) -> bool:
        """True when the ledger cannot show that the verdict rests on something observed: every record the finding
        cites is a Terraform plan (it says what Terraform would build, not what exists), or it cites a record the ledger
        does not hold. Such a finding can open a contradiction but never close one as fixed."""
        kinds = [self.evidence[i].kind for i in finding.evidenceIds if i in self.evidence]
        if len(kinds) != len(finding.evidenceIds):
            return True
        return bool(kinds) and all(kind is EvidenceKind.TF_PLAN for kind in kinds)

    def _accepted_as_it_is(self, proposal: ReviewProposal, contradictions: list[Contradiction]) -> bool:
        """Did a person already decline exactly this? Only when every contradiction behind it was open at that answer
        and was part of what they answered: a new resource, or one that was fixed and broke again, is asked about."""
        behind = [c for c in contradictions if c.claimId in proposal.claimIds]
        for declined in self.list_proposals(proposal.decisionId, status=ProposalStatus.REJECTED.value):
            if (declined.kind, declined.claimIds) != (proposal.kind, proposal.claimIds):
                continue
            answers = [a.at for a in self.approvals_for(declined.proposalId) if a.decision is ApprovalDecision.REJECT]
            if answers and all(
                c.firstSeenAt <= max(answers) and (not c.resourceId or c.resourceId in declined.impactedResourceIds)
                for c in behind
            ):
                return True
        return False

    def findings_for(self, decision_id: str) -> list[DriftFinding]:
        return [f for f in self.findings.values() if f.decisionId == decision_id]

    def open_contradictions(self, decision_id: str | None = None) -> list[Contradiction]:
        return [
            c
            for c in self.contradictions.values()
            if c.resolvedAt is None and (decision_id is None or c.decisionId == decision_id)
        ]

    def open_proposals(self, decision_id: str | None = None) -> list[ReviewProposal]:
        return [
            p
            for p in self.proposals.values()
            if p.status.value == "open" and (decision_id is None or p.decisionId == decision_id)
        ]

    def list_proposals(self, decision_id: str | None = None, *, status: str | None = None) -> list[ReviewProposal]:
        return [
            p
            for p in self.proposals.values()
            if (status is None or p.status.value == status) and (decision_id is None or p.decisionId == decision_id)
        ]

    def get_proposal(self, proposal_id: str) -> ReviewProposal:
        try:
            return self.proposals[proposal_id]
        except KeyError:
            raise NotFound(proposal_id) from None

    def update_proposal(self, proposal: ReviewProposal) -> ReviewProposal:
        self.get_proposal(proposal.proposalId)
        self.proposals[proposal.proposalId] = proposal
        return proposal

    def add_approval(self, approval: Approval) -> Approval:
        self.approvals[approval.approvalId] = approval
        return approval

    def approvals_for(self, proposal_id: str) -> list[Approval]:
        return [a for a in self.approvals.values() if a.proposalId == proposal_id]

    # keeping it
    def dump(self) -> dict[str, Any]:
        """Everything in the ledger as JSON-ready data. Every table is copied before it is read, so a record added
        meanwhile by another thread does no harm."""
        data: dict[str, Any] = {"schemaVersion": LEDGER_SCHEMA}
        for name, _, is_list in TABLES:
            data[name] = {
                key: [item.model_dump(mode="json") for item in kept] if is_list else kept.model_dump(mode="json")
                for key, kept in dict(getattr(self, name)).items()
            }
        data["evaluatedProposals"] = sorted(self._evaluated_proposals)
        return data

    def load(self, data: Any) -> None:
        """Replace the content with what `dump` gave. Every record is checked by its model; anything missing, unknown
        or of another schema version raises ValueError and leaves the ledger as it was."""
        if not isinstance(data, dict) or data.get("schemaVersion") != LEDGER_SCHEMA:
            raise ValueError("the kept ledger is not of a version this engine reads")
        if set(data) != {"schemaVersion", "evaluatedProposals", *(name for name, _, _ in TABLES)}:
            raise ValueError("the kept ledger misses a table, or has one this engine does not know")
        try:
            tables = {
                name: TypeAdapter(dict[str, list[model] if is_list else model]).validate_python(data[name])
                for name, model, is_list in TABLES
            }
            evaluated = TypeAdapter(set[str]).validate_python(data["evaluatedProposals"])
        except ValueError:  # from None: the validator's own text quotes the records
            raise ValueError("the kept ledger holds a record that is not valid") from None
        for name, table in tables.items():
            setattr(self, name, table)
        self._evaluated_proposals = evaluated

    def prune(self, now: datetime, *, keep_expired: timedelta = KEEP_EXPIRED_EVIDENCE) -> None:
        """Drop what no longer says anything: findings older than a decision's last two evaluations, and evidence that
        expired over a week ago and that no kept finding, open contradiction or open proposal cites. Decisions,
        approvals, contradictions, proposals and the summaries of past checks always stay. A reading of Azure that a
        later one answered again goes at once, unless something cites it: nothing is judged on it any more, and hourly
        readings would add up. `keep_expired` replaces the week."""
        findings = list(self.findings.values())
        evaluations: dict[str, set[datetime]] = {}
        for finding in findings:
            evaluations.setdefault(finding.decisionId, set()).add(finding.evaluatedAt)
        kept = {decision: sorted(times)[-KEPT_FINDINGS:] for decision, times in evaluations.items()}
        for finding in findings:
            if finding.evaluatedAt not in kept[finding.decisionId]:
                self.findings.pop(finding.findingId, None)
        citing = [*self.findings.values(), *self.open_contradictions(), *self.open_proposals()]
        cited = {evidence_id for record in citing for evidence_id in record.evidenceIds}
        ever_cited = cited.union(*(p.evidenceIds for p in self.proposals.values()))
        records = list(self.evidence.values())
        speaking = {record.evidenceId for record in current_records(records)}
        for record in records:
            expired = record.expiresAt is not None and record.expiresAt < now - keep_expired
            answered_again = record.evidenceId not in speaking and record.evidenceId not in ever_cited
            if answered_again or (expired and record.evidenceId not in cited):
                self.evidence.pop(record.evidenceId, None)
