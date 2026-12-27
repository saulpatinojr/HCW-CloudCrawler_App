"""The evidence-reading detectors over the recorded Azure MCP results, through the drift engine."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from cloud_crawler_core.detectors import DETECTORS, EvidenceDetector
from cloud_crawler_core.drift import evaluate_decision
from cloud_crawler_core.hashing import sha256_text
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import (
    Approval,
    ApprovalDecision,
    DecisionScope,
    Evidence,
    EvidenceClass,
    EvidenceKind,
    Expectation,
    Operator,
    ProposalKind,
    ProposalStatus,
    ScopeKind,
    Selector,
    SourceProvenance,
    SourceType,
    Subject,
    Verdict,
)
from core_fixtures import NOW, SAMPLES, make_decision

RECORDINGS = SAMPLES / "azure-mcp"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
INITIATIVE = "/providers/Microsoft.Authorization/policySetDefinitions/00000000-0000-0000-0000-000000000031"


def observed(name: str, tool: str) -> Evidence:
    payload = json.loads((RECORDINGS / f"{name}.json").read_text(encoding="utf-8"))["structuredContent"]
    return ingest(
        kind=EvidenceKind.AZURE_MCP_RESULT,
        evidence_class=EvidenceClass.OBSERVED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.AZURE_MCP, tool=tool, serverVersion="3.0.0"),
        authenticated=True,
        now=NOW,
    )


@pytest.fixture
def advisor() -> list[Evidence]:
    return [
        observed("advisor_recommendation_list", "advisor_recommendation_list"),
        observed("advisor_recommendation_list.retirement", "advisor_recommendation_list"),
    ]


@pytest.fixture
def policy() -> list[Evidence]:
    return [observed("policy_assignment_list", "policy_assignment_list")]


def decision(detector_id: str, expectation: Expectation, parameters: dict | None = None, **kwargs):
    record = make_decision(detector_id=detector_id, expectation=expectation, selector=Selector(), **kwargs)
    claim = record.claims[0].model_copy(update={"parameters": parameters or {}})
    return record.model_copy(update={"claims": [claim]})


def test_registry_holds_the_three_evidence_detectors():
    for detector_id in ("advisor-findings", "retirement-exposure", "policy-assignment-present"):
        assert isinstance(DETECTORS[detector_id], EvidenceDetector)
        assert DETECTORS[detector_id].tools


def test_advisor_findings_contradicts_new_and_notes_dismissed(advisor):
    result = evaluate_decision(
        decision("advisor-findings", Expectation(property="openFindings", operator=Operator.EQ, value=0)),
        advisor,
        now=NOW,
    )
    by_resource = {f.resourceId.rsplit("/", 1)[-1]: f for f in result.findings}
    assert by_resource["hcw-sample-sql-01"].verdict is Verdict.CONTRADICTED
    assert by_resource["hcw-sample-sql-01"].observed["openFindings"] == 1
    dismissed = by_resource["hcw-sample-cosmos-prod-01"]
    assert dismissed.verdict is Verdict.SUPPORTED and dismissed.observed["acceptedRisk"] is True
    assert dismissed.observed["dismissReason"].startswith("Risk accepted")
    assert result.summary.contradicted == 1 and result.summary.supported == 1 and result.summary.unknown == 0
    assert all(f.evidenceIds == [advisor[0].evidenceId] for f in result.findings)  # each cites the record it read
    [proposal] = result.proposals
    assert proposal.kind is ProposalKind.CONTRADICTION


def test_advisor_findings_supported_when_nothing_matches(advisor):
    result = evaluate_decision(
        decision(
            "advisor-findings",
            Expectation(property="openFindings", operator=Operator.EQ, value=0),
            {"category": "Cost", "impact": "Low"},
        ),
        advisor,
        now=NOW,
    )
    [finding] = result.findings
    assert (
        finding.verdict is Verdict.SUPPORTED and finding.observed == {"openFindings": 0} and finding.resourceId is None
    )


def test_advisor_findings_respects_resource_types_and_scope(advisor):
    record = decision("advisor-findings", Expectation(property="openFindings", operator=Operator.EQ, value=0))
    claim = record.claims[0].model_copy(
        update={"selector": Selector(resourceTypes=["microsoft.documentdb/databaseaccounts"])}
    )
    result = evaluate_decision(record.model_copy(update={"claims": [claim]}), advisor, now=NOW)
    assert [f.verdict for f in result.findings] == [Verdict.SUPPORTED]  # only the dismissed Cosmos row matches
    out_of_scope = record.model_copy(
        update={"scope": DecisionScope(subscriptionIds=["00000000-0000-0000-0000-000000000009"])}
    )
    result = evaluate_decision(out_of_scope, advisor, now=NOW)
    [finding] = result.findings  # every row lies outside the scope: the records say nothing about it
    assert finding.verdict is Verdict.UNKNOWN and finding.evidenceIds == []


def test_evidence_detectors_answer_unknown_without_evidence(policy):
    result = evaluate_decision(
        decision("advisor-findings", Expectation(property="openFindings", operator=Operator.EQ, value=0)),
        policy,
        now=NOW,
    )
    [finding] = result.findings
    assert finding.verdict is Verdict.UNKNOWN and "advisor_recommendation_list" in (finding.unknownReason or "")
    assert result.summary.coverage == 0.0 and result.summary.score is None


def test_retirement_exposure_opens_a_retirement_proposal(advisor):
    result = evaluate_decision(
        decision(
            "retirement-exposure",
            Expectation(property="exposedResources", operator=Operator.EQ, value=0),
            {"withinDays": 180},
        ),
        advisor,
        now=NOW,
    )
    [finding] = result.findings
    assert finding.verdict is Verdict.CONTRADICTED and finding.resourceId.endswith("/hcw-sample-redis-01")
    assert finding.observed["retirementDate"] == "2027-03-31"
    [proposal] = result.proposals
    assert proposal.kind is ProposalKind.RETIREMENT and proposal.title.startswith("Service retirement: ")
    assert (
        "2027-03-31" in proposal.title
        and proposal.dueBy is not None
        and proposal.dueBy.date().isoformat() == "2027-03-31"
    )
    assert proposal.impactedResourceIds == [finding.resourceId]
    assert proposal.recommendedActions[0].source == "advisor" and proposal.recommendedActions[0].action.startswith(
        "Migrate"
    )
    assert len(proposal.migrationConsiderations) == 3


def test_retirement_exposure_window_and_past_dates(advisor):
    narrow = evaluate_decision(
        decision(
            "retirement-exposure",
            Expectation(property="exposedResources", operator=Operator.EQ, value=0),
            {"withinDays": 30},
        ),
        advisor,
        now=NOW,
    )
    [finding] = narrow.findings
    assert finding.verdict is Verdict.SUPPORTED and finding.observed == {"exposedResources": 0, "withinDays": 30}
    later = evaluate_decision(
        decision(
            "retirement-exposure",
            Expectation(property="exposedResources", operator=Operator.EQ, value=0),
            {"withinDays": 1},
        ),
        advisor,
        now=NOW + timedelta(days=400),  # the date is past: still exposed, never silently fine
    )
    assert later.findings[0].verdict is Verdict.UNKNOWN or later.summary.unknown == 1  # evidence expired by then


def test_retirement_notice_without_a_date_is_unknown():
    payload = json.loads((RECORDINGS / "advisor_recommendation_list.retirement.json").read_text())["structuredContent"]
    payload["recommendations"][0]["properties"]["extendedProperties"].pop("retirementDate")
    record = ingest(
        kind=EvidenceKind.AZURE_MCP_RESULT,
        evidence_class=EvidenceClass.OBSERVED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=SUBSCRIPTION),
        provenance=SourceProvenance(sourceType=SourceType.AZURE_MCP, tool="advisor_recommendation_list"),
        authenticated=True,
        now=NOW,
    )
    result = evaluate_decision(
        decision("retirement-exposure", Expectation(property="exposedResources", operator=Operator.EQ, value=0)),
        [record],
        now=NOW,
    )
    [finding] = result.findings
    assert finding.verdict is Verdict.UNKNOWN and "retirement date" in (finding.unknownReason or "")


def test_policy_assignment_present(policy):
    supported = evaluate_decision(
        decision(
            "policy-assignment-present",
            Expectation(property="assigned", operator=Operator.EQ, value=True),
            {"policyDefinitionId": INITIATIVE.upper(), "enforcementMode": "default"},
        ),
        policy,
        now=NOW,
    )
    [finding] = supported.findings
    assert finding.verdict is Verdict.SUPPORTED and finding.resourceId.endswith("/hcw-sample-baseline")
    assert finding.observed["scope"] == f"/subscriptions/{SUBSCRIPTION}"
    missing = evaluate_decision(
        decision(
            "policy-assignment-present",
            Expectation(property="assigned", operator=Operator.EQ, value=True),
            {"policyDefinitionId": INITIATIVE.replace("31", "32")},
        ),
        policy,
        now=NOW,
    )
    [finding] = missing.findings
    assert finding.verdict is Verdict.CONTRADICTED and finding.observed == {
        "assigned": False,
        "scope": f"/subscriptions/{SUBSCRIPTION}",
        "assignmentsAtScope": 1,
    }
    wrong_scope = evaluate_decision(
        decision(
            "policy-assignment-present",
            Expectation(property="assigned", operator=Operator.EQ, value=True),
            {
                "policyDefinitionId": INITIATIVE,
                "scope": f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-hcw-sample-prod",
            },
        ),
        policy,
        now=NOW,
    )
    assert wrong_scope.findings[0].verdict is Verdict.CONTRADICTED


@pytest.mark.parametrize(
    ("detector_id", "expectation", "parameters", "message"),
    [
        (
            "advisor-findings",
            Expectation(property="openFindings", operator=Operator.EQ, value=1),
            {},
            "takes expectation",
        ),
        (
            "retirement-exposure",
            Expectation(property="exposed", operator=Operator.EQ, value=0),
            {},
            "takes expectation",
        ),
        (
            "policy-assignment-present",
            Expectation(property="assigned", operator=Operator.NEQ, value=True),
            {},
            "takes expectation",
        ),
        (
            "policy-assignment-present",
            Expectation(property="assigned", operator=Operator.EQ, value=True),
            {},
            "policyDefinitionId",
        ),
    ],
)
def test_authoring_errors(detector_id, expectation, parameters, message, advisor, policy):
    with pytest.raises(ValueError, match=message):
        evaluate_decision(decision(detector_id, expectation, parameters), advisor + policy, now=NOW)


# --- which records speak: the newest run's answer, and only for the question it was asked ----------------------------

RELIABILITY = {"subscription": SUBSCRIPTION, "category": "HighAvailability", "impact": "High", "status": "New"}
RETIREMENTS = {
    "subscription": SUBSCRIPTION,
    "sub-category": "ServiceUpgradeAndRetirement",
    "retirement-date": f"le:{(NOW + timedelta(days=180)).date().isoformat()}",
}
NO_OPEN_FINDINGS = Expectation(property="openFindings", operator=Operator.EQ, value=0)
NOTHING_EXPOSED = Expectation(property="exposedResources", operator=Operator.EQ, value=0)


def collected(asked: dict, name: str | None, *, run: str = "run_1", hours: int = 0) -> Evidence:
    """One answer of a collection run: a recording's rows, or none (`name` None)."""
    payload = {"recommendations": []}
    if name:
        payload = json.loads((RECORDINGS / f"{name}.json").read_text(encoding="utf-8"))["structuredContent"]
    return ingest(
        kind=EvidenceKind.AZURE_MCP_RESULT,
        evidence_class=EvidenceClass.OBSERVED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=SUBSCRIPTION),
        provenance=SourceProvenance(
            sourceType=SourceType.AZURE_MCP,
            tool="advisor_recommendation_list",
            parametersRedacted={k: sha256_text(json.dumps(v)) for k, v in asked.items()},
        ),
        authenticated=True,
        now=NOW + timedelta(hours=hours),
        collection_run_id=run,
    )


def verdicts(detector_id: str, expectation: Expectation, evidence: list[Evidence], parameters: dict | None = None):
    result = evaluate_decision(decision(detector_id, expectation, parameters), evidence, now=NOW + timedelta(hours=2))
    return [f.verdict for f in result.findings]


def test_a_later_run_replaces_what_an_earlier_one_found():
    broken = collected(RELIABILITY, "advisor_recommendation_list")
    fixed = collected(RELIABILITY, None, run="run_2", hours=1)
    assert Verdict.CONTRADICTED in verdicts("advisor-findings", NO_OPEN_FINDINGS, [broken])
    for order in ([broken, fixed], [fixed, broken]):
        assert verdicts("advisor-findings", NO_OPEN_FINDINGS, order) == [Verdict.SUPPORTED]
    # and reading the same thing twice does not count it twice
    again = collected(RELIABILITY, "advisor_recommendation_list", run="run_2", hours=1)
    assert verdicts("advisor-findings", NO_OPEN_FINDINGS, [broken, again]) == verdicts(
        "advisor-findings", NO_OPEN_FINDINGS, [broken]
    )


def test_a_later_run_of_another_day_replaces_the_retirements_too():
    exposed = collected(RETIREMENTS, "advisor_recommendation_list.retirement")
    tomorrow = f"le:{(NOW + timedelta(days=181)).date().isoformat()}"
    moved = collected({**RETIREMENTS, "retirement-date": tomorrow}, None, run="run_2", hours=1)
    assert verdicts("retirement-exposure", NOTHING_EXPOSED, [exposed, moved]) == [Verdict.SUPPORTED]


def test_the_answer_to_another_question_is_not_a_clean_bill():
    retirements, reliability = collected(RETIREMENTS, None), collected(RELIABILITY, None)
    assert verdicts("advisor-findings", NO_OPEN_FINDINGS, [retirements]) == [Verdict.UNKNOWN]
    assert verdicts("retirement-exposure", NOTHING_EXPOSED, [reliability]) == [Verdict.UNKNOWN]
    assert verdicts("advisor-findings", NO_OPEN_FINDINGS, [reliability], {"category": "Cost"}) == [Verdict.UNKNOWN]
    assert verdicts("advisor-findings", NO_OPEN_FINDINGS, [retirements, reliability]) == [Verdict.SUPPORTED]
    assert verdicts("advisor-findings", NO_OPEN_FINDINGS, [reliability], {"category": "highavailability"}) == [
        Verdict.SUPPORTED
    ]
    assert verdicts("retirement-exposure", NOTHING_EXPOSED, [retirements, reliability]) == [Verdict.SUPPORTED]


# --- what an answer can and cannot show ------------------------------------------------------------------------------

OTHER = "00000000-0000-0000-0000-000000000004"


def answer(tool: str, rows: list[dict], asked: dict, *, subscription: str = SUBSCRIPTION, hours: int = 0, cut=False):
    key = "assignments" if tool == "policy_assignment_list" else "recommendations"
    return ingest(
        kind=EvidenceKind.AZURE_MCP_RESULT,
        evidence_class=EvidenceClass.OBSERVED,
        payload={key: rows, "areResultsTruncated": cut},
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=subscription),
        provenance=SourceProvenance(
            sourceType=SourceType.AZURE_MCP,
            tool=tool,
            parametersRedacted={k: sha256_text(json.dumps(v)) for k, v in asked.items()},
        ),
        authenticated=True,
        now=NOW + timedelta(hours=hours),
        collection_run_id=f"run_{hours}",
    )


def recommendation(status: str | None = "New", **extended) -> dict:
    path = RECORDINGS / "advisor_recommendation_list.json"
    [row, *_] = json.loads(path.read_text(encoding="utf-8"))["structuredContent"]["recommendations"]
    row["properties"].pop("recommendationStatus")
    if status:
        row["properties"]["recommendationStatus"] = status
    row["properties"].setdefault("extendedProperties", {}).update(extended)
    return row


def judged(detector_id, expectation, evidence, parameters=None, subscriptions=(SUBSCRIPTION, OTHER), **scope):
    record = decision(detector_id, expectation, parameters)
    record = record.model_copy(update={"scope": DecisionScope(subscriptionIds=list(subscriptions), **scope)})
    return evaluate_decision(record, evidence, now=NOW + timedelta(hours=2))


def test_one_subscriptions_answer_does_not_speak_for_another():
    here = answer("advisor_recommendation_list", [], RELIABILITY)
    there = answer("advisor_recommendation_list", [], RELIABILITY, subscription=OTHER)
    result = judged("advisor-findings", NO_OPEN_FINDINGS, [here])
    assert [f.verdict for f in result.findings] == [Verdict.UNKNOWN] and result.summary.coverage == 0.0
    assert [f.verdict for f in judged("advisor-findings", NO_OPEN_FINDINGS, [here, there]).findings] == [
        Verdict.SUPPORTED
    ]
    # Something open in the one that answered is still said, and the other lowers coverage.
    broken = answer("advisor_recommendation_list", [recommendation()], RELIABILITY)
    result = judged("advisor-findings", NO_OPEN_FINDINGS, [broken])
    assert [f.verdict for f in result.findings] == [Verdict.CONTRADICTED, Verdict.UNKNOWN]
    assert result.summary.coverage == 0.5


def test_a_policy_is_missing_only_where_the_list_was_read():
    wanted = {"policyDefinitionId": INITIATIVE, "scope": f"/subscriptions/{OTHER}"}
    assigned = Expectation(property="assigned", operator=Operator.EQ, value=True)
    asked = {"subscription": SUBSCRIPTION}
    here = answer("policy_assignment_list", [], asked)
    there = answer("policy_assignment_list", [], {"subscription": OTHER}, subscription=OTHER)

    def verdict(evidence, parameters=wanted, **scope):
        [finding] = judged("policy-assignment-present", assigned, evidence, parameters, **scope).findings
        return finding.verdict

    assert verdict([here]) is Verdict.UNKNOWN
    assert verdict([here, there]) is Verdict.CONTRADICTED
    assert verdict([there]) is Verdict.CONTRADICTED  # only that subscription's list is needed
    # Only the management group's assignments are left: the list was read, and the policy is not on it.
    group = "/providers/microsoft.management/managementgroups/hcw-sample"
    row = {"id": f"{group}/a", "name": "a", "policyDefinitionId": INITIATIVE, "scope": group}
    inherited = answer("policy_assignment_list", [row], {"subscription": OTHER}, subscription=OTHER)
    assert verdict([inherited]) is Verdict.CONTRADICTED
    assert verdict([inherited], {**wanted, "scope": group}, subscriptions=(OTHER,)) is Verdict.SUPPORTED
    direct = {**row, "id": f"/subscriptions/{OTHER}/a", "scope": f"/subscriptions/{OTHER}"}
    narrowed = answer("policy_assignment_list", [direct], {"subscription": OTHER}, subscription=OTHER)
    assert verdict([narrowed], resourceGroupNames=["rg-hcw-sample-prod"]) is Verdict.SUPPORTED


def test_a_retirement_query_speaks_only_for_the_days_it_looked_ahead():
    def asked(days: int) -> dict:
        return {**RETIREMENTS, "retirement-date": f"le:{(NOW + timedelta(days=days)).date().isoformat()}"}

    record = answer("advisor_recommendation_list", [], asked(180))
    for within, verdict in ((30, Verdict.SUPPORTED), (180, Verdict.SUPPORTED), (181, Verdict.UNKNOWN)):
        result = judged(
            "retirement-exposure", NOTHING_EXPOSED, [record], {"withinDays": within}, subscriptions=(SUBSCRIPTION,)
        )
        assert [f.verdict for f in result.findings] == [verdict], within


def test_an_answer_that_was_cut_short_shows_what_it_holds_and_no_more():
    whole = answer("advisor_recommendation_list", [recommendation()], RELIABILITY)
    cut = answer("advisor_recommendation_list", [], RELIABILITY, hours=1, cut=True)

    def seen(*evidence):
        findings = judged("advisor-findings", NO_OPEN_FINDINGS, list(evidence), subscriptions=(SUBSCRIPTION,)).findings
        return [f.verdict for f in findings]

    assert seen(cut) == [Verdict.UNKNOWN]
    assert seen(whole, cut) == [Verdict.CONTRADICTED]  # the open one may be among what was left out
    later = answer("advisor_recommendation_list", [], RELIABILITY, hours=2)
    assert seen(whole, cut, later) == [Verdict.SUPPORTED]
    holds_one = answer("advisor_recommendation_list", [recommendation()], RELIABILITY, cut=True)
    assert seen(holds_one) == [Verdict.CONTRADICTED, Verdict.UNKNOWN]


@pytest.mark.parametrize(
    ("status", "verdict"),
    [(None, Verdict.UNKNOWN), ("Rejected", Verdict.UNKNOWN), ("Completed", Verdict.SUPPORTED)],
)
def test_a_status_that_is_not_known_is_not_nothing_open(status, verdict):
    record = answer("advisor_recommendation_list", [recommendation(status)], RELIABILITY)
    [finding] = judged("advisor-findings", NO_OPEN_FINDINGS, [record], subscriptions=(SUBSCRIPTION,)).findings
    assert finding.verdict is verdict


def test_a_recommendation_two_queries_return_counts_once():
    row = recommendation(recommendationSubCategory="ServiceUpgradeAndRetirement", retirementDate="2027-01-31")
    both = [answer("advisor_recommendation_list", [row], asked) for asked in (RELIABILITY, RETIREMENTS)]
    result = judged("advisor-findings", NO_OPEN_FINDINGS, both, subscriptions=(SUBSCRIPTION,))
    assert [f.verdict for f in result.findings] == [Verdict.CONTRADICTED]


# --- the wider questions a run asks: every category, no impact, at most 100 rows ------------------------------------

CATEGORIES = ("HighAvailability", "Security", "Cost", "Performance", "OperationalExcellence")


def asked_for(category: str) -> dict:
    return {"subscription": SUBSCRIPTION, "category": category, "status": "New", "top": 100}


def advice(category: str, impact: str) -> dict:
    row = recommendation()
    row["properties"].update(category=category, impact=impact)
    return row


@pytest.mark.parametrize("impact", ["High", "Medium", "Low"])
@pytest.mark.parametrize("category", CATEGORIES)
def test_every_category_and_impact_is_answered_by_its_own_list(category, impact):
    def seen(record, **parameters):
        findings = judged("advisor-findings", NO_OPEN_FINDINGS, [record], parameters, (SUBSCRIPTION,)).findings
        return [f.verdict for f in findings]

    wanted = {"category": category, "impact": impact}
    tool, asked = "advisor_recommendation_list", asked_for(category)
    assert seen(answer(tool, [advice(category, impact)], asked), **wanted) == [Verdict.CONTRADICTED]
    assert seen(answer(tool, [], asked), **wanted) == [Verdict.SUPPORTED]
    # one of another impact is on the list, so none of this impact is a real answer
    other = "Low" if impact == "High" else "High"
    assert seen(answer(tool, [advice(category, other)], asked), **wanted) == [Verdict.SUPPORTED]
    # the first 100 of more: what is on it counts, what is not on it is not known
    assert seen(answer(tool, [], asked, cut=True), **wanted) == [Verdict.UNKNOWN]
    assert seen(answer(tool, [advice(category, impact)], asked, cut=True), **wanted) == [
        Verdict.CONTRADICTED,
        Verdict.UNKNOWN,
    ]
    # and the list of another category says nothing about this one
    elsewhere = next(c for c in CATEGORIES if c != category)
    assert seen(answer(tool, [], asked_for(elsewhere)), **wanted) == [Verdict.UNKNOWN]


def test_a_narrower_question_still_does_not_answer_a_wider_one():
    high_only = answer("advisor_recommendation_list", [], {**asked_for("Cost"), "impact": "High"})
    for impact, verdict in (("High", Verdict.SUPPORTED), ("Low", Verdict.UNKNOWN)):
        wanted = {"category": "Cost", "impact": impact}
        [finding] = judged("advisor-findings", NO_OPEN_FINDINGS, [high_only], wanted, (SUBSCRIPTION,)).findings
        assert finding.verdict is verdict


def test_the_two_year_retirement_list_answers_for_two_years_and_not_a_day_more():
    horizon = f"le:{(NOW + timedelta(days=730)).date().isoformat()}"
    record = answer("advisor_recommendation_list", [], {**RETIREMENTS, "retirement-date": horizon, "top": 100})
    for within, verdict in ((730, Verdict.SUPPORTED), (731, Verdict.UNKNOWN)):
        [finding] = judged(
            "retirement-exposure", NOTHING_EXPOSED, [record], {"withinDays": within}, (SUBSCRIPTION,)
        ).findings
        assert finding.verdict is verdict


def test_a_recommendation_keeps_its_explanation():
    [row] = observed("advisor_recommendation_list.cost", "advisor_recommendation_list").payload["rows"]
    assert row["description"].startswith("The cache used less") and row["benefits"] == "Lower monthly cost"
    assert row["learnMoreLink"].startswith("https://learn.microsoft.com/")


def checked(ledger: InMemoryLedger, held, hours: int, *rows: dict):
    """One reading and one check of the ledger's only decision."""
    ledger.evidence.clear()
    ledger.add_evidence(answer("advisor_recommendation_list", list(rows), RELIABILITY, hours=hours))
    at = NOW + timedelta(hours=hours)
    return ledger.record(evaluate_decision(held, ledger.evidence_for(held, now=at), now=at))


def decline(ledger: InMemoryLedger, proposal, hours: float) -> None:
    ledger.update_proposal(proposal.model_copy(update={"status": ProposalStatus.REJECTED}))
    at = NOW + timedelta(hours=hours)
    ledger.add_approval(
        Approval(approvalId=f"apr_{hours}", proposalId=proposal.proposalId, decision=ApprovalDecision.REJECT,
                 actorId="sha256:x", at=at, evidenceSnapshotHash="sha256:y")
    )  # fmt: skip


def test_a_recommendation_that_went_away_is_closed_and_asked_about_when_it_comes_back():
    ledger, held = InMemoryLedger(), decision("advisor-findings", NO_OPEN_FINDINGS)
    ledger.add_decision(held)
    [asked] = checked(ledger, held, 0, recommendation()).proposals
    decline(ledger, asked, 0.5)
    assert checked(ledger, held, 1, recommendation()).proposals == [], "declined, and nothing is new"
    assert checked(ledger, held, 2).contradictions == [] and ledger.open_contradictions() == []
    assert len(checked(ledger, held, 3, recommendation()).proposals) == 1


def test_a_second_recommendation_about_the_same_resource_is_asked_about():
    ledger, held = InMemoryLedger(), decision("advisor-findings", NO_OPEN_FINDINGS)
    ledger.add_decision(held)
    first, second = recommendation(), recommendation()
    second["id"] += "-2"
    second["properties"]["recommendationTypeId"] = "00000000-0000-0000-0000-0000000000aa"
    [asked] = checked(ledger, held, 0, first).proposals
    decline(ledger, asked, 0.5)
    both = checked(ledger, held, 1, first, second)
    assert len(both.proposals) == 1 and len(ledger.open_contradictions()) == 2
    # the first one goes away; the other stays open, and so does the question
    assert len(checked(ledger, held, 2, second).proposals) == 1 and len(ledger.open_contradictions()) == 1


def test_a_question_the_other_copy_still_has_open_closes_once_it_was_declined():
    ledger, held = InMemoryLedger(), decision("advisor-findings", NO_OPEN_FINDINGS)
    ledger.add_decision(held)
    [asked] = checked(ledger, held, 0, recommendation()).proposals
    double = asked.model_copy(update={"proposalId": "prop_other"})
    ledger.proposals[double.proposalId] = double
    ledger._evaluated_proposals.add(double.proposalId)
    decline(ledger, asked, 0.5)
    assert checked(ledger, held, 1, recommendation()).proposals == [] and ledger.open_proposals() == []
