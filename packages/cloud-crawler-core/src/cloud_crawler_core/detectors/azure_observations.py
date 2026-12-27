"""The detectors that read Azure MCP observations (website proposal, section 15 table): `advisor-findings`,
`retirement-exposure` and `policy-assignment-present`. Each reads the normalised rows of one tool's results
(`ingest.observations_of`), keeps the rows inside the decision's scope, and answers for the claim: one finding per
matching observation, or one finding saying nothing matched. The verdict rule of every detector holds: a row the
evidence does not carry is never a contradiction, and no usable evidence at all is `unknown` (the drift engine says
so before any detector runs).

Two rules decide which records speak. Of the records collection runs made, only the newest answer to each question
counts: a recommendation fixed since the last run must not stay open until the older record expires. And a record can
show that something is absent only if its query asked for it: the retirement list says nothing about reliability.

Expectations are fixed by detector, as the table states them, and anything else is an authoring error:
- `advisor-findings`: `openFindings eq 0`. Parameters `category` (default HighAvailability) and `impact` (default
  High) select the rows. A `New` row in scope is contradicted; a `Dismissed` or `Postponed` row is supported and
  carries `acceptedRisk: true` with the Advisor dismiss reason (the proposal: those are not contradictions).
- `retirement-exposure`: `exposedResources eq 0`. Parameter `withinDays` (default 180). A `ServiceUpgradeAndRetirement`
  row whose retirement date is on or before now + withinDays (a date already past counts) is contradicted.
- `policy-assignment-present`: `assigned eq true`. Parameters `policyDefinitionId` (required, matched
  case-insensitively), `scope` (default the subscription of the decision's first scoped subscription, else any) and
  `enforcementMode` (optional).
"""

from __future__ import annotations

import json
from collections.abc import Callable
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
RETIREMENT_DATE = "retirement-date"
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


def _current(evidence: list[Evidence]) -> list[Evidence]:
    """Without the collection-run records a later run answered again. Records handed in by hand are all kept."""
    newest: dict[tuple, Evidence] = {}
    for record in evidence:
        if record.collectionRunId is None:
            continue
        held = newest.get(_question(record))
        if held is None or record.retrievedAt >= held.retrievedAt:
            newest[_question(record)] = record
    return [r for r in evidence if r.collectionRunId is None or newest[_question(r)] is r]


def _covers(record: Evidence, allowed: dict[str, str | None]) -> bool:
    """Did the query leave room for the rows a claim asks about? `allowed` names the filters that do, each with the only
    value it may have (None: any). A record that kept no parameters is taken as unfiltered."""
    return all(
        name == "subscription" or (name in allowed and allowed[name] in (None, value))
        for name, value in record.provenance.parametersRedacted.items()
    )


def _require(claim: Claim, prop: str, value: Any) -> None:
    expectation = claim.expectation
    if expectation.property != prop or expectation.operator is not Operator.EQ or expectation.value != value:
        raise ValueError(
            f"claim {claim.claimId}: detector {claim.detectorId} takes expectation {prop} eq {value!r}, "
            f"got {expectation.property} {expectation.operator.value} {expectation.value!r}"
        )


def _rows(
    evidence: list[Evidence], tool: str, scope: DecisionScope, covers: Callable[[Evidence], bool] = lambda _: True
) -> tuple[list[tuple[dict[str, Any], str]], list[str]]:
    """The in-scope rows of every usable record of `tool`, each with the id of the record it came from, and the ids
    of every record that spoke for the scope (one that carried in-scope rows, or an empty result) and for the question
    (`covers`). A record whose rows all lie outside the scope says nothing about it."""
    rows: list[tuple[dict[str, Any], str]] = []
    evidence_ids: list[str] = []
    for record in _current(evidence):
        parsed = observations_of(record)
        if parsed is None or parsed[0] != tool:
            continue
        kept = [r for r in parsed[1] if scope_matches(scope, r.get("subscriptionId"), r.get("resourceGroup"))]
        if (kept or parsed[1] == []) and covers(record):
            evidence_ids.append(record.evidenceId)
        rows.extend((r, record.evidenceId) for r in kept)
    return rows, evidence_ids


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
        rows, evidence_ids = _rows(evidence, ADVISOR_LIST, scope, lambda record: _covers(record, allowed))
        findings: list[DriftFinding] = []
        for row, evidence_id in rows:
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
            else:
                continue  # Completed: nothing open, nothing to note
            findings.append(
                self.finding(
                    claim,
                    verdict,
                    resource_id=row.get("resourceId"),
                    observed=observed,
                    evidence_ids=[evidence_id],
                    now=now,
                )
            )
        if not evidence_ids and not any(f.verdict is Verdict.CONTRADICTED for f in findings):
            # Nothing broken was seen, and nothing asked the question: that is not the same as "none".
            findings.append(
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable advisor_recommendation_list result in scope",
                )
            )
        if not findings:
            findings.append(
                self.finding(
                    claim,
                    Verdict.SUPPORTED,
                    resource_id=None,
                    observed={"openFindings": 0},
                    evidence_ids=evidence_ids,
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
        rows, evidence_ids = _rows(evidence, ADVISOR_LIST, scope, lambda record: _covers(record, allowed))
        findings: list[DriftFinding] = []
        for row, evidence_id in rows:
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
        if not evidence_ids and not any(f.verdict is Verdict.CONTRADICTED for f in findings):
            # Nothing broken was seen, and nothing asked the question: that is not the same as "none".
            findings.append(
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable advisor_recommendation_list result in scope",
                )
            )
        if not findings:
            findings.append(
                self.finding(
                    claim,
                    Verdict.SUPPORTED,
                    resource_id=None,
                    observed={"exposedResources": 0, "withinDays": within},
                    evidence_ids=evidence_ids,
                    now=now,
                )
            )
        return findings


class PolicyAssignmentPresent(EvidenceDetector):
    detector_id = "policy-assignment-present"
    question = "Is the declared policy definition or initiative assigned at the scope?"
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
        rows, evidence_ids = _rows(evidence, POLICY_LIST, scope)
        if not evidence_ids:
            return [
                self.finding(
                    claim,
                    Verdict.UNKNOWN,
                    resource_id=None,
                    observed={},
                    evidence_ids=[],
                    now=now,
                    unknown_reason="no usable policy_assignment_list result in scope",
                )
            ]
        matches = [
            (r, evidence_id)
            for r, evidence_id in rows
            if (r.get("policyDefinitionId") or "") == definition
            and (not wanted_scope or (r.get("scope") or "") == wanted_scope)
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
        return [
            self.finding(
                claim,
                Verdict.CONTRADICTED,
                resource_id=None,
                observed={"assigned": False, "scope": wanted_scope or None, "assignmentsAtScope": len(rows)},
                evidence_ids=evidence_ids,
                now=now,
            )
        ]


ADVISOR_FINDINGS = AdvisorFindings()
RETIREMENT_EXPOSURE = RetirementExposure()
POLICY_ASSIGNMENT_PRESENT = PolicyAssignmentPresent()
