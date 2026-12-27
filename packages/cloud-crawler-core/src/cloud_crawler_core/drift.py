"""The drift engine: a decision's claims against the evidence in hand.

For each claim: the detector runs over every normalised resource carried by evidence that is of a required class,
not expired, and not below the claim's evidence requirement. Findings feed contradictions (one per claim and
resource) and one review proposal per contradicted claim. Scoring follows the program rule: the score is the
severity-weighted share of supported findings among observed ones; unknown lowers coverage, never score.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import NamedTuple

from cloud_crawler_core.detectors import get_detector
from cloud_crawler_core.detectors.azure_observations import current_records, cut_short
from cloud_crawler_core.detectors.base import Detector, EvidenceDetector, tag_of
from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import RESOURCE_KINDS, listed_resources_of, observations_of, resources_of
from cloud_crawler_core.models import (
    SEVERITY_WEIGHTS,
    Claim,
    Contradiction,
    DecisionRecord,
    DriftFinding,
    DriftResult,
    DriftSummary,
    Evidence,
    EvidenceClass,
    EvidenceKind,
    EvidenceRequirement,
    NormalizedResource,
    ProposalKind,
    RecommendedAction,
    ReviewProposal,
    Verdict,
)
from cloud_crawler_core.normalize.azure_mcp import GROUP_LIST, GROUP_RESOURCE_LIST

DEFAULT_REQUIREMENT = EvidenceRequirement(claimId="", requiredClasses=[EvidenceClass.OBSERVED, EvidenceClass.IMPORTED])


def _requirement_for(decision: DecisionRecord, claim: Claim) -> EvidenceRequirement:
    for requirement in decision.evidenceRequirements:
        if requirement.claimId == claim.claimId:
            return requirement
    return DEFAULT_REQUIREMENT


def _usable(evidence: Evidence, requirement: EvidenceRequirement, now: datetime) -> bool:
    if evidence.evidenceClass not in requirement.requiredClasses:
        return False
    if evidence.expiresAt is not None and evidence.expiresAt <= now:
        return False
    age_hours = (now - evidence.retrievedAt).total_seconds() / 3600
    return age_hours <= requirement.maxAgeHours


def _scope_state(decision: DecisionRecord, resource: NormalizedResource) -> bool | None:
    """Is the resource in the decision's scope? None when the scope names tags and the row's tags are not carried by its
    evidence: the row is neither in nor out, and each claim answers `unknown` for it."""
    scope = decision.scope
    if scope.subscriptionIds and (resource.subscriptionId or "") not in {s.lower() for s in scope.subscriptionIds}:
        return False
    if scope.resourceGroupNames and (resource.resourceGroup or "").lower() not in {
        g.lower() for g in scope.resourceGroupNames
    }:
        return False
    if scope.tagSelectors:
        if "tags" in resource.notCarried:
            return None
        return all(tag_of(resource, key) == value for key, value in scope.tagSelectors.items())
    return True


def _wanted(decision: DecisionRecord, claim: Claim) -> set[str]:
    """The subscriptions the claim is about. None when neither it nor the decision names one: it is about all."""
    scope = {s.lower() for s in decision.scope.subscriptionIds}
    selector = {s.lower() for s in claim.selector.subscriptionIds}
    return scope & selector if scope and selector else scope or selector


def _rank(evidence: Evidence) -> int:
    """A plan describes what Terraform would build, not what exists: its rows never replace the rows of any other kind
    for the same resource, whichever record is later. Among records of one rank the later record wins."""
    return 0 if evidence.kind is EvidenceKind.TF_PLAN else 1


def _top_level(resource_id: str) -> str | None:
    """The id of the resource itself, or of the one it is a part of (a database's server). None for what a list of
    resources never has: a resource group, or something attached to another resource, such as a lock."""
    parts = resource_id.lower().split("/")
    return "/".join(parts[:9]) if parts.count("providers") == 1 and parts[5:6] == ["providers"] else None


class _WholeList(NamedTuple):
    at: datetime
    ids: set[str]
    groups: set[str]  # the resource groups the reading saw


def _whole_lists(lists: list[Evidence], evidence: list[Evidence]) -> dict[str, _WholeList]:
    """For each subscription whose resources a collection run listed to the end: what it saw. Azure's own answer is for
    one resource group, so one handed in by hand is never the whole list."""
    whole: dict[str, _WholeList] = {}
    for record in sorted(lists, key=lambda e: e.retrievedAt):
        by_group = "resource-group" in record.provenance.parametersRedacted
        if not record.subject.subscriptionId or not record.collectionRunId or by_group or cut_short(record):
            continue
        rows = listed_resources_of(record)
        groups = {(row.resourceGroup or "").lower() for row in rows}
        for other in evidence:  # a group with nothing in it is in the run's list of groups only
            parsed = observations_of(other) if other.collectionRunId == record.collectionRunId else None
            if parsed is not None and parsed[0] == GROUP_LIST:
                groups |= {str(row.get("name") or "").lower() for row in parsed[1]}
        whole[record.subject.subscriptionId.lower()] = _WholeList(record.retrievedAt, {r.id for r in rows}, groups)
    return whole


def _gone(row: NormalizedResource, record: Evidence, lists: dict[str, _WholeList]) -> bool:
    """Was the resource deleted since this record was handed in? A later, whole list of its subscription says so, as
    long as the reading saw its resource group: one it did not see may be gone, or closed to whoever read."""
    later = lists.get(row.subscriptionId or "")
    top = _top_level(row.id)
    return (
        later is not None
        and later.at > record.retrievedAt
        and (row.resourceGroup or "").lower() in later.groups
        and top is not None
        and top not in later.ids
    )


def deleted_since(contradiction: Contradiction, evidence: list[Evidence]) -> bool:
    """Does a whole list, read after the problem was last seen, show that its resource is gone?"""
    top = _top_level(contradiction.resourceId or "")
    if top is None:
        return False
    lists = [e for e in current_records(evidence) if e.provenance.tool == GROUP_RESOURCE_LIST]
    parts = top.split("/")
    later = _whole_lists(lists, evidence).get(parts[2])
    return (
        later is not None and later.at > contradiction.lastSeenAt and parts[4] in later.groups and top not in later.ids
    )


def still_read(decision: DecisionRecord, contradiction: Contradiction, evidence: list[Evidence], now: datetime) -> bool:
    """Is what showed the problem still counted, so that a check that does not find it again says something? When that
    ran out, nobody looked at the resource again. What Advisor and Azure Policy answer is about the whole scope."""
    claim = next((c for c in decision.claims if c.claimId == contradiction.claimId), None)
    if claim is None:
        return False
    if isinstance(get_detector(claim.detectorId), EvidenceDetector):
        return True
    requirement = _requirement_for(decision, claim)
    held = {e.evidenceId for e in evidence if _usable(e, requirement, now)}
    return bool(contradiction.evidenceIds) and held.issuperset(contradiction.evidenceIds)


def _in_part(record: Evidence, wanted: set[str], whole: dict[str, _WholeList]) -> bool:
    """Does this record hold only a part of what the claim is about, with no whole list to make up for the rest?"""
    if record.provenance.tool == GROUP_RESOURCE_LIST:
        about = {(record.subject.subscriptionId or "").lower()}
    elif record.kind is EvidenceKind.ARG_EXPORT and cut_short(record):
        about = {(record.subject.subscriptionId or "").lower(), *(r.subscriptionId or "" for r in resources_of(record))}
    else:
        return False
    if len(about) > 1 or "" in about:  # it was asked about more than one: what is missing can be of any of them
        return not wanted or not wanted <= whole.keys()
    if wanted and not about & wanted:
        return False
    later = whole.get(next(iter(about)))
    listed_since = record.kind is not EvidenceKind.ARG_EXPORT and cut_short(record)
    return later is None or (listed_since and later.at < record.retrievedAt)


def _unread(decision: DecisionRecord, claim: Claim, usable: list[Evidence]) -> bool:
    """Is there a subscription the claim is about whose resources nothing in hand describes?"""
    wanted = _wanted(decision, claim)
    for record in usable:
        if record.kind in RESOURCE_KINDS or record.provenance.tool == GROUP_RESOURCE_LIST:
            wanted.discard((record.subject.subscriptionId or "").lower())
            wanted -= {row.subscriptionId for row in resources_of(record)}
    return bool(wanted)


def _unanswered(claim: Claim, detector: Detector, reason: str, now: datetime) -> DriftFinding:
    return DriftFinding(
        findingId=new_id("finding"),
        claimId=claim.claimId,
        decisionId=claim.decisionId,
        verdict=Verdict.UNKNOWN,
        expected={claim.expectation.property: claim.expectation.value},
        unknownReason=reason,
        detectorId=detector.detector_id,
        detectorVersion=detector.version,
        evaluatedAt=now,
    )


def evaluate_decision(
    decision: DecisionRecord,
    evidence: list[Evidence],
    *,
    now: datetime | None = None,
) -> DriftResult:
    now = now or datetime.now(UTC)
    findings: list[DriftFinding] = []
    lists = [e for e in current_records(evidence) if e.provenance.tool == GROUP_RESOURCE_LIST]
    for claim in decision.claims:
        detector = get_detector(claim.detectorId)
        requirement = _requirement_for(decision, claim)
        usable = [e for e in evidence if _usable(e, requirement, now)]
        if isinstance(detector, EvidenceDetector):
            findings.extend(detector.evaluate(claim, usable, scope=decision.scope, now=now))
            continue
        resources: dict[str, tuple[int, NormalizedResource, str]] = {}  # id -> (rank, row, the record it came from)
        undecided: dict[str, tuple[int, NormalizedResource, str]] = {}
        usable_lists = [e for e in lists if _usable(e, requirement, now)]
        whole = _whole_lists(usable_lists, usable)
        out_of_scope: set[str] = set()  # ids an observed record put out of scope
        for record in usable:
            rank = _rank(record)
            for row in resources_of(record):
                if rank > 0 and _gone(row, record, whole):
                    continue
                state = _scope_state(decision, row)
                if state is False:
                    if rank > 0:  # what an earlier record said about it no longer counts
                        out_of_scope.add(row.id)
                        resources.pop(row.id, None)
                    continue
                if state and rank > 0:
                    out_of_scope.discard(row.id)
                target = resources if state else undecided
                current = target.get(row.id)
                if current is None or rank >= current[0]:  # a later record of the same resource wins, of equal rank
                    target[row.id] = (rank, row, record.evidenceId)
        # An observed row that puts a resource out of the scope, or that cannot be placed in it, outranks a plan row
        # of the same resource: the plan cannot bring it back in, and cannot answer for it.
        observed_elsewhere = out_of_scope | {rid for rid, entry in undecided.items() if entry[0] > 0}
        for rid in observed_elsewhere:
            if rid in resources and resources[rid][0] == 0:
                del resources[rid]
        unsure = {rid: entry for rid, entry in undecided.items() if rid not in resources and rid not in out_of_scope}
        # What a plain list of resources adds: those nothing above describes. It cannot answer for their settings and
        # says so, which is how a resource missing from an uploaded export shows up as not known instead of not at all.
        listed: dict[str, tuple[NormalizedResource, str]] = {}
        settings_unread: dict[str, tuple[NormalizedResource, str]] = {}
        wanted = _wanted(decision, claim)
        exports = [e for e in usable if e.kind is EvidenceKind.ARG_EXPORT]
        incomplete = any(_in_part(e, wanted, whole) for e in [*usable_lists, *exports])
        for record in usable_lists:
            for row in listed_resources_of(record):
                held = resources.get(row.id) or undecided.get(row.id)
                if row.id in out_of_scope or (held and (held[0] > 0 or not detector.from_list)):
                    continue
                # Only a plan describes it so far, and this rule is about what the list did observe: the list answers.
                resources.pop(row.id, None)
                unsure.pop(row.id, None)
                state = _scope_state(decision, row)
                if state is None:
                    unsure[row.id] = (1, row, record.evidenceId)
                elif state:
                    (listed if detector.from_list else settings_unread)[row.id] = (row, record.evidenceId)
        if not (resources or unsure or listed or settings_unread or incomplete):
            reason = "no usable evidence in scope (none, expired, or of a class the claim does not accept)"
            findings.append(_unanswered(claim, detector, reason, now))
            continue
        if resources:
            evaluated = detector.evaluate(claim, [row for _, row, _ in resources.values()], evidence_ids=[], now=now)
            for finding in evaluated:
                if finding.resourceId in resources:
                    finding.evidenceIds = [resources[finding.resourceId][2]]
            findings.extend(evaluated)
        if listed:
            evaluated = detector.evaluate(claim, [row for row, _ in listed.values()], evidence_ids=[], now=now)
            for finding in evaluated:
                finding.evidenceIds = [listed[finding.resourceId][1]]
            findings.extend(evaluated)
        for _, row, evidence_id in unsure.values():
            finding = detector.undecided(
                claim,
                row,
                "the evidence behind this resource does not carry its tags, so the decision's scope cannot be applied",
                evidence_ids=[evidence_id],
                now=now,
            )
            if finding is not None:
                findings.append(finding)
        for row, evidence_id in settings_unread.values():
            finding = detector.undecided(
                claim, row, "only the resource's name, type and region were read", evidence_ids=[evidence_id], now=now
            )
            # None: the claim is not about this resource, and evaluating it says exactly that
            findings.extend(
                [finding] if finding else detector.evaluate(claim, [row], evidence_ids=[evidence_id], now=now)
            )
        if incomplete:
            findings.append(_unanswered(claim, detector, "the list of resources is not complete", now))
        elif _unread(decision, claim, usable):
            findings.append(_unanswered(claim, detector, "not every subscription in scope was read", now))
    contradictions = _contradictions(findings, now)
    proposals = _proposals(decision, findings, contradictions, now)
    return DriftResult(
        decisionId=decision.decisionId,
        evaluatedAt=now,
        findings=findings,
        contradictions=contradictions,
        proposals=proposals,
        summary=summarise(decision, findings),
    )


def _contradictions(findings: list[DriftFinding], now: datetime) -> list[Contradiction]:
    return [
        Contradiction(
            contradictionId=new_id("contradiction"),
            claimId=f.claimId,
            decisionId=f.decisionId,
            resourceId=f.resourceId,
            evidenceIds=list(f.evidenceIds),
            observed=dict(f.observed),
            expected=dict(f.expected),
            firstSeenAt=now,
            lastSeenAt=now,
        )
        for f in findings
        if f.verdict is Verdict.CONTRADICTED
    ]


def _proposals(
    decision: DecisionRecord, findings: list[DriftFinding], contradictions: list[Contradiction], now: datetime
) -> list[ReviewProposal]:
    by_claim: dict[str, list[Contradiction]] = defaultdict(list)
    for contradiction in contradictions:
        by_claim[contradiction.claimId].append(contradiction)
    claims = {c.claimId: c for c in decision.claims}
    proposals: list[ReviewProposal] = []
    for claim_id, items in by_claim.items():
        claim = claims[claim_id]
        resource_ids = [c.resourceId for c in items if c.resourceId]
        evidence_ids = sorted({eid for c in items for eid in c.evidenceIds})
        if claim.detectorId == "retirement-exposure":
            proposals.append(_retirement_proposal(decision, claim, items, evidence_ids, now))
            continue
        proposals.append(
            ReviewProposal(
                proposalId=new_id("proposal"),
                kind=ProposalKind.CONTRADICTION,
                decisionId=decision.decisionId,
                claimIds=[claim_id],
                evidenceIds=evidence_ids,
                impactedResourceIds=resource_ids,
                title=f"Claim contradicted: {claim.statement}",
                rationale=(
                    f"{len(items)} resource(s) in scope of decision {decision.decisionId} contradict claim "
                    f"{claim_id} ({claim.detectorId}, severity {claim.severity.value})."
                ),
                recommendedActions=[
                    RecommendedAction(action="Bring the resource(s) in line with the decision", source="catalog"),
                    RecommendedAction(
                        action="Or revise the decision and record the accepted risk", source="catalog", effort="low"
                    ),
                ],
                createdAt=now,
            )
        )
    return proposals


def _retirement_proposal(
    decision: DecisionRecord,
    claim: Claim,
    items: list[Contradiction],
    evidence_ids: list[str],
    now: datetime,
) -> ReviewProposal:
    """What a retirement asks the architects to decide (website proposal, section 14): the impacted resources, the
    date, the Advisor description and remediation, and migration considerations assembled by rule."""
    dates = sorted({str(c.observed.get("retirementDate")) for c in items if c.observed.get("retirementDate")})
    features = sorted(
        {str(c.observed.get("retirementFeatureName")) for c in items if c.observed.get("retirementFeatureName")}
    )
    due = datetime.fromisoformat(dates[0]).replace(tzinfo=UTC) if dates else None
    actions = [
        RecommendedAction(action=str(c.observed["solution"]), source="advisor", destructive=False)
        for c in items
        if c.observed.get("solution")
    ]
    seen: set[str] = set()
    actions = [a for a in actions if not (a.action in seen or seen.add(a.action))]
    return ReviewProposal(
        proposalId=new_id("proposal"),
        kind=ProposalKind.RETIREMENT,
        decisionId=decision.decisionId,
        claimIds=[claim.claimId],
        evidenceIds=evidence_ids,
        impactedResourceIds=[c.resourceId for c in items if c.resourceId],
        title="Service retirement: "
        + (", ".join(features) if features else "a service in scope")
        + (f" on {dates[0]}" if dates else ""),
        rationale=(
            f"{len(items)} resource(s) in scope of decision {decision.decisionId} depend on a service that Advisor "
            f"reports as retiring within {claim.parameters.get('withinDays', 180)} days (claim {claim.claimId})."
        ),
        migrationConsiderations=[
            "Confirm the retirement date and the replacement offering in the Advisor notice and Service Health",
            "Check whether the replacement keeps the decision's claims (zone redundancy, private access, region)",
            "Plan data migration and cut-over before the retirement date; record the accepted risk if it slips",
        ],
        recommendedActions=actions
        or [
            RecommendedAction(action="Migrate to the replacement offering before the retirement date", source="catalog")
        ],
        dueBy=due,
        createdAt=now,
    )


def summarise(decision: DecisionRecord, findings: list[DriftFinding]) -> DriftSummary:
    weights = {c.claimId: SEVERITY_WEIGHTS[c.severity] for c in decision.claims}
    summary = DriftSummary()
    supported_weight = 0
    observed_weight = 0
    for finding in findings:
        weight = weights.get(finding.claimId, 1)
        if finding.verdict is Verdict.SUPPORTED:
            summary.supported += 1
            supported_weight += weight
            observed_weight += weight
        elif finding.verdict is Verdict.CONTRADICTED:
            summary.contradicted += 1
            observed_weight += weight
        elif finding.verdict is Verdict.UNKNOWN:
            summary.unknown += 1
        else:
            summary.notApplicable += 1
    observed = summary.supported + summary.contradicted
    summary.score = round(100.0 * supported_weight / observed_weight, 1) if observed_weight else None
    summary.coverage = round(observed / (observed + summary.unknown), 3) if (observed + summary.unknown) else None
    return summary
