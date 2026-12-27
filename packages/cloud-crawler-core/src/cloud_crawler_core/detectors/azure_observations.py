"""The detectors that read Azure MCP observations (website proposal, section 15 table): `advisor-findings`,
`retirement-exposure` and `policy-assignment-present`. Each reads the normalised rows of one tool's results
(`ingest.observations_of`), keeps the rows inside the decision's scope, and answers for the claim: one finding per
matching observation, or one finding saying nothing matched. The verdict rule of every detector holds: a row the
evidence does not carry is never a contradiction, and no usable evidence at all is `unknown` (the drift engine says
so before any detector runs).

Three rules decide which records speak. Of the records collection runs made, only the newest whole answer to each
question counts: a recommendation fixed since the last run must not stay open until the older record expires. A record
can show that something is absent only if its query asked for it (the retirement list says nothing about reliability)
and the answer was not cut short. And absence has to be shown for every subscription in scope: one that was not
answered for is `unknown`, however clean the others are.

Expectations are fixed by detector, as the table states them, and anything else is an authoring error:
- `advisor-findings`: `openFindings eq 0`. Parameters `category` (default HighAvailability) and `impact` (default
  High) select the rows. A `New` row in scope is contradicted; a `Dismissed` or `Postponed` row is supported and
  carries `acceptedRisk: true` with the Advisor dismiss reason (the proposal: those are not contradictions). A
  `Completed` row is nothing open; a row with any other status, or none, is unknown.
- `retirement-exposure`: `exposedResources eq 0`. Parameter `withinDays` (default 180). A `ServiceUpgradeAndRetirement`
  row whose retirement date is on or before now + withinDays (a date already past counts) is contradicted.
- `policy-assignment-present`: `assigned eq true`. Parameters `policyDefinitionId` (required, matched
  case-insensitively), `scope` (default the subscription of the decision's first scoped subscription, else any) and
  `enforcementMode` (optional).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from cloud_crawler_core.detectors.base import EvidenceDetector, scope_matches
from cloud_crawler_core.hashing import sha256_text
from cloud_crawler_core.ingest import observations_of
from cloud_crawler_core.models import Claim, DecisionScope, DriftFinding, Evidence, Operator, Verdict

ADVISOR_LIST = "advisor_recommendation_list"
POLICY_LIST = "policy_assignment_list"
RETIREMENT_SUBCATEGORY = "serviceupgradeandretirement"
OPEN_STATUS = "new"
ACCEPTED_RISK_STATUSES = ("dismissed", "postponed")
CLOSED_STATUS = "completed"
RETIREMENT_DATE = "retirement-date"
LONGEST_HORIZON_DAYS = 3660  # how far ahead a query may have looked and still be recognised
# How Advisor spells its values. A record keeps only the hash of what was asked, so a claim's own spelling is brought to
# these before the two are compared.
_SPELLINGS = {
    s.lower(): s
    for s in ("HighAvailability", "Security", "Performance", "Cost", "OperationalExcellence", "High", "Medium", "Low")
}


def _asked(value: str) -> str:
    """The hash provenance keeps of a query value."""
    return sha256_text(json.dumps(_SPELLINGS.get(value.lower(), value)))


def _question(record: Evidence) -> tuple:
    """What a collection run asked. The retirement horizon moves with the day, so its value is not part of it."""
    asked = record.provenance.parametersRedacted
    return (
        record.provenance.tool,
        record.subject.scope,
        record.subject.subscriptionId,
        tuple(sorted((k, "" if k == RETIREMENT_DATE else v) for k, v in asked.items())),
    )


def cut_short(record: Evidence) -> bool:
    return isinstance(record.payload, dict) and record.payload.get("truncated") is True


def current_records(evidence: list[Evidence]) -> list[Evidence]:
    """Without the collection-run records a later run answered again. Records handed in by hand are all kept, and an
    answer that was cut short replaces nothing: what it leaves out may still be there."""
    newest: dict[tuple, Evidence] = {}
    for record in evidence:
        if record.collectionRunId is None or cut_short(record):
            continue
        held = newest.get(_question(record))
        if held is None or record.retrievedAt >= held.retrievedAt:
            newest[_question(record)] = record

    def speaks(record: Evidence) -> bool:
        if record.collectionRunId is None:
            return True
        held = newest.get(_question(record))
        return held is None or held is record or (cut_short(record) and record.retrievedAt > held.retrievedAt)

    return [r for r in evidence if speaks(r)]


def _covers(record: Evidence, allowed: dict[str, str | None]) -> bool:
    """Did the query leave room for the rows a claim asks about? `allowed` names the filters that do, each with the only
    value it may have (None: any). `top` only limits how many rows come back, and a record says when it was cut short. A
    record that kept no parameters is taken as unfiltered."""
    return all(
        name in ("subscription", "top") or (name in allowed and allowed[name] in (None, value))
        for name, value in record.provenance.parametersRedacted.items()
    )


def _looked_ahead(record: Evidence, days: int) -> bool:
    """Did the retirement query reach at least `days` past the day it was asked? Only the hash of its date is kept, so
    the dates it could have been are tried. A query without a date had no limit."""
    asked = record.provenance.parametersRedacted.get(RETIREMENT_DATE)
    if asked is None:
        return True
    day = record.retrievedAt.astimezone(UTC).date()
    return any(
        asked == sha256_text(json.dumps(f"le:{(day + timedelta(days=n)).isoformat()}"))
        for n in range(days, LONGEST_HORIZON_DAYS + 1)
    )


def _require(claim: Claim, prop: str, value: Any) -> None:
    expectation = claim.expectation
    if expectation.property != prop or expectation.operator is not Operator.EQ or expectation.value != value:
        raise ValueError(
            f"claim {claim.claimId}: detector {claim.detectorId} takes expectation {prop} eq {value!r}, "
            f"got {expectation.property} {expectation.operator.value} {expectation.value!r}"
        )


@dataclass
class _Read:
    """What the usable records of one tool say about a scope."""

    rows: list[tuple[dict[str, Any], str]]  # each in-scope row once, with the id of the record it came from
    evidence_ids: list[str]  # the records that can show something is absent
    missing: bool  # is there a subscription in scope, or the whole scope, that none of those speaks for?


def _read(
    evidence: list[Evidence],
    tool: str,
    scope: DecisionScope,
    covers: Callable[[Evidence], bool],
    subscriptions: list[str] | None = None,
) -> _Read:
    """`covers` says whether a record's query asked the claim's question; `subscriptions` whom the claim is about
    (default: those of the scope). A record speaks for the subscription it was read from. One handed in without a
    subscription speaks for those its rows name, and for the whole scope when it is empty."""
    needed = {s.lower() for s in (scope.subscriptionIds if subscriptions is None else subscriptions)}
    rows: dict[Any, tuple[dict[str, Any], str]] = {}
    evidence_ids: list[str] = []
    answered: set[str] = set()
    for record in sorted(current_records(evidence), key=lambda r: r.retrievedAt):
        parsed = observations_of(record)
        if parsed is None or parsed[0] != tool:
            continue
        own = (record.subject.subscriptionId or "").lower()
        spoken_for = {own} if own else ({r.get("subscriptionId") or "" for r in parsed[1]} or needed)
        if covers(record) and not cut_short(record) and (not needed or spoken_for & needed):
            evidence_ids.append(record.evidenceId)
            answered |= spoken_for
        for row in parsed[1]:
            if scope_matches(scope, row.get("subscriptionId"), row.get("resourceGroup")):
                # Two queries can return the same row; the later answer is the one that counts.
                rows[row.get("id") or len(rows)] = (row, record.evidenceId)
    return _Read(list(rows.values()), evidence_ids, bool(needed - answered) or not evidence_ids)


def _types_match(claim: Claim, row: dict[str, Any]) -> bool:
    types = {t.lower() for t in claim.selector.resourceTypes}
    return not types or (row.get("impactedField") or "") in types


def _positive_int(parameters: dict[str, Any], name: str) -> None:
    value = parameters.get(name)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
        raise ValueError(f"the parameter {name} must be an integer of at least 1")


class AdvisorFindings(EvidenceDetector):
    detector_id = "advisor-findings"
    question = "Are there open Advisor recommendations of the claimed category and impact in scope?"
    parameters = ("category", "impact")
    tools = (ADVISOR_LIST,)

    def validate_claim(self, claim: Claim) -> None:
        _require(claim, "openFindings", 0)
        for name in ("category", "impact"):
            if name in claim.parameters and not isinstance(claim.parameters[name], str):
                raise ValueError(f"claim {claim.claimId}: the parameter {name} must be a string")

    def evaluate(
        self, claim: Claim, evidence: list[Evidence], *, scope: DecisionScope, now: datetime
    ) -> list[DriftFinding]:
        _require(claim, "openFindings", 0)
        category = str(claim.parameters.get("category", "HighAvailability")).lower()
        impact = str(claim.parameters.get("impact", "High")).lower()
        allowed = {"category": _asked(category), "impact": _asked(impact), "status": _asked("New")}
        read = _read(evidence, ADVISOR_LIST, scope, lambda record: _covers(record, allowed))
        findings: list[DriftFinding] = []
        for row, evidence_id in read.rows:
            if (row.get("category") or "").lower() != category or (row.get("impact") or "").lower() != impact:
                continue
            if not _types_match(claim, row):
                continue
            status = (row.get("status") or "").lower()
            observed = {
                "openFindings": 1 if status == OPEN_STATUS else 0,
                "status": row.get("status"),
                "recommendationTypeId": row.get("recommendationTypeId"),
                "problem": row.get("problem"),
            }
            if status == OPEN_STATUS:
                verdict = Verdict.CONTRADICTED
            elif status in ACCEPTED_RISK_STATUSES:
                verdict = Verdict.SUPPORTED
                observed["acceptedRisk"] = True
                observed["dismissReason"] = row.get("dismissReason")
            elif status == CLOSED_STATUS:
                continue  # nothing open, nothing to note
            else:
                verdict = Verdict.UNKNOWN
                observed.pop("openFindings")
            findings.append(
                self.finding(
                    claim,
                    verdict,
                    resource_id=row.get("resourceId"),
                    observed=observed,
                    evidence_ids=[evidence_id],
                    now=now,
                    unknown_reason=(
                        "the recommendation carries no status this version knows"
                        if verdict is Verdict.UNKNOWN
                        else None
                    ),
                )
            )
        if read.missing:
            # Nothing asked the question for part of the scope: that is not the same as "none".
            findings.append(
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable advisor_recommendation_list result for all or part of the scope",
                )
            )
        if not findings:
            findings.append(
                self.finding(
                    claim,
                    Verdict.SUPPORTED,
                    resource_id=None,
                    observed={"openFindings": 0},
                    evidence_ids=read.evidence_ids,
                    now=now,
                )
            )
        return findings


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return (
            datetime.fromisoformat(value.replace("Z", "+00:00")).date() if "T" in value else date.fromisoformat(value)
        )
    except ValueError:
        return None


class RetirementExposure(EvidenceDetector):
    detector_id = "retirement-exposure"
    question = "Does a resource in scope depend on a service retiring within the claimed window?"
    parameters = ("withinDays",)
    tools = (ADVISOR_LIST,)

    def validate_claim(self, claim: Claim) -> None:
        _require(claim, "exposedResources", 0)
        try:
            _positive_int(claim.parameters, "withinDays")
        except ValueError as exc:
            raise ValueError(f"claim {claim.claimId}: {exc}") from None

    def evaluate(
        self, claim: Claim, evidence: list[Evidence], *, scope: DecisionScope, now: datetime
    ) -> list[DriftFinding]:
        _require(claim, "exposedResources", 0)
        within = int(claim.parameters.get("withinDays", 180))
        horizon = (now.astimezone(UTC) + timedelta(days=within)).date()
        allowed = {"sub-category": _asked("ServiceUpgradeAndRetirement"), RETIREMENT_DATE: None}
        read = _read(
            evidence,
            ADVISOR_LIST,
            scope,
            lambda record: _covers(record, allowed) and _looked_ahead(record, within),
        )
        findings: list[DriftFinding] = []
        for row, evidence_id in read.rows:
            if (row.get("subCategory") or "").lower() != RETIREMENT_SUBCATEGORY or not _types_match(claim, row):
                continue
            retirement = _parse_date(row.get("retirementDate"))
            observed = {
                "exposedResources": 1,
                "retirementDate": row.get("retirementDate"),
                "retirementFeatureName": row.get("retirementFeatureName"),
                "withinDays": within,
                "problem": row.get("problem"),
                "solution": row.get("solution"),
            }
            if retirement is None:
                findings.append(
                    self.finding(
                        claim,
                        Verdict.UNKNOWN,
                        resource_id=row.get("resourceId"),
                        observed=observed,
                        evidence_ids=[evidence_id],
                        now=now,
                        unknown_reason="the retirement notice carries no parseable retirement date",
                    )
                )
            elif retirement <= horizon:
                findings.append(
                    self.finding(
                        claim,
                        Verdict.CONTRADICTED,
                        resource_id=row.get("resourceId"),
                        observed=observed,
                        evidence_ids=[evidence_id],
                        now=now,
                    )
                )
        if read.missing:
            # Nothing asked the question for part of the scope: that is not the same as "none".
            findings.append(
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable advisor_recommendation_list result for all or part of the scope",
                )
            )
        if not findings:
            findings.append(
                self.finding(
                    claim,
                    Verdict.SUPPORTED,
                    resource_id=None,
                    observed={"exposedResources": 0, "withinDays": within},
                    evidence_ids=read.evidence_ids,
                    now=now,
                )
            )
        return findings


class PolicyAssignmentPresent(EvidenceDetector):
    detector_id = "policy-assignment-present"
    question = "Is the declared policy definition or initiative assigned at the scope?"
    parameters = ("policyDefinitionId", "scope", "enforcementMode")
    tools = (POLICY_LIST,)

    def validate_claim(self, claim: Claim) -> None:
        _require(claim, "assigned", True)
        definition = claim.parameters.get("policyDefinitionId")
        if not isinstance(definition, str) or not definition.strip():
            raise ValueError(f"claim {claim.claimId}: the parameter policyDefinitionId is required")
        for name in ("scope", "enforcementMode"):
            if name in claim.parameters and not isinstance(claim.parameters[name], str):
                raise ValueError(f"claim {claim.claimId}: the parameter {name} must be a string")

    def evaluate(
        self, claim: Claim, evidence: list[Evidence], *, scope: DecisionScope, now: datetime
    ) -> list[DriftFinding]:
        _require(claim, "assigned", True)
        definition = str(claim.parameters.get("policyDefinitionId", "")).lower()
        if not definition:
            raise ValueError(f"claim {claim.claimId}: the parameter policyDefinitionId is required")
        wanted_scope = str(claim.parameters.get("scope", "")).lower() or (
            f"/subscriptions/{scope.subscriptionIds[0].lower()}" if scope.subscriptionIds else ""
        )
        mode = str(claim.parameters.get("enforcementMode", "")).lower()
        # A claim about one subscription needs that subscription's list, whatever else is in scope. The assignment's own
        # scope is compared below, so the decision's is not applied to the rows: a management group's assignment
        # carries no subscription, and a subscription's no resource group.
        owner = re.match(r"/subscriptions/([^/]+)", wanted_scope)
        read = _read(
            evidence,
            POLICY_LIST,
            DecisionScope() if wanted_scope else scope,
            lambda record: _covers(record, {}),
            [owner.group(1)] if owner else scope.subscriptionIds,
        )
        at_scope = [(r, i) for r, i in read.rows if not wanted_scope or (r.get("scope") or "") == wanted_scope]
        matches = [
            (r, evidence_id)
            for r, evidence_id in at_scope
            if (r.get("policyDefinitionId") or "") == definition
            and (not mode or (r.get("enforcementMode") or "").lower() == mode)
        ]
        if matches:
            return [
                self.finding(
                    claim,
                    Verdict.SUPPORTED,
                    resource_id=m.get("id"),
                    observed={"assigned": True, "scope": m.get("scope"), "enforcementMode": m.get("enforcementMode")},
                    evidence_ids=[evidence_id],
                    now=now,
                )
                for m, evidence_id in matches
            ]
        if read.missing:
            return [
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable policy_assignment_list result for all or part of the scope",
                )
            ]
        return [
            self.finding(
                claim,
                Verdict.CONTRADICTED,
                resource_id=None,
                observed={"assigned": False, "scope": wanted_scope or None, "assignmentsAtScope": len(at_scope)},
                evidence_ids=read.evidence_ids,
                now=now,
            )
        ]


ADVISOR_FINDINGS = AdvisorFindings()
RETIREMENT_EXPOSURE = RetirementExposure()
POLICY_ASSIGNMENT_PRESENT = PolicyAssignmentPresent()
