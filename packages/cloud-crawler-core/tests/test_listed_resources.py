"""A plain list of resources (`group_resource_list`) in the drift engine: it answers for names, types and regions, says
"not known" for settings, gives way to an uploaded export, and a list that was cut short is never the whole story."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from cloud_crawler_core.drift import evaluate_decision
from cloud_crawler_core.hashing import sha256_text
from cloud_crawler_core.ingest import ingest, listed_resources_of, resources_of
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import (
    DecisionScope,
    DriftResult,
    Evidence,
    EvidenceClass,
    EvidenceKind,
    Expectation,
    Operator,
    ScopeKind,
    Selector,
    SourceProvenance,
    SourceType,
    Subject,
    Verdict,
)
from cloud_crawler_core.normalize import IngestionError
from core_fixtures import NOW, make_decision
from terraform_fixtures import change_entry, plan_of

HERE = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000004"
STORAGE = "Microsoft.Storage/storageAccounts"
VAULT = "Microsoft.KeyVault/vaults"
S, C, U, N = Verdict.SUPPORTED, Verdict.CONTRADICTED, Verdict.UNKNOWN, Verdict.NOT_APPLICABLE
YES = Expectation(property="answer", operator=Operator.EQ, value=True)
IN_CENTRAL = Expectation(property="location", operator=Operator.IN, value=["centralus"])
TLS_1_2 = Expectation(property="tls", operator=Operator.GTE, value=1.2)


def arm(name: str, rtype: str = STORAGE, *, group: str = "rg-hcw-sample-prod", subscription: str = HERE) -> str:
    return f"/subscriptions/{subscription}/resourceGroups/{group}/providers/{rtype}/{name}"


def row(name: str, rtype: str = STORAGE, location: str = "centralus", **where: str) -> dict[str, Any]:
    return {"id": arm(name, rtype, **where), "name": name, "type": rtype, "location": location}


def listed(*rows: dict[str, Any], hours: int = 0, cut: bool = False, subscription: str = HERE) -> Evidence:
    return ingest(
        kind=EvidenceKind.AZURE_MCP_RESULT,
        evidence_class=EvidenceClass.OBSERVED,
        payload={"resources": list(rows), "areResultsTruncated": cut},
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=subscription),
        provenance=SourceProvenance(
            sourceType=SourceType.AZURE_MCP,
            tool="group_resource_list",
            parametersRedacted={"subscription": sha256_text(json.dumps(subscription))},
        ),
        authenticated=True,
        now=NOW + timedelta(hours=hours),
        collection_run_id=f"run_{hours}",
    )


def groups(*names: str, hours: int = 0) -> Evidence:
    """The list of resource groups of the same collection run as `listed(hours=...)`."""
    return listed().model_copy(
        update={
            "evidenceId": f"ev_groups_{hours}",
            "payload": {"tool": "group_list", "rows": [{"name": name} for name in names]},
            "provenance": SourceProvenance(sourceType=SourceType.AZURE_MCP, tool="group_list"),
            "retrievedAt": NOW + timedelta(hours=hours),
            "collectionRunId": f"run_{hours}",
        }
    )


def uploaded(kind: EvidenceKind, payload: Any, *, hours: int = 0) -> Evidence:
    return ingest(
        kind=kind,
        evidence_class=EvidenceClass.IMPORTED,
        payload=payload,
        subject=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=HERE),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=NOW + timedelta(hours=hours),
    )


def export(*rows: dict[str, Any], hours: int = 0) -> Evidence:
    return uploaded(EvidenceKind.ARG_EXPORT, {"data": list(rows)}, hours=hours)


def judge(
    detector_id: str,
    expectation: Expectation,
    *evidence: Evidence,
    parameters: dict[str, Any] | None = None,
    selector: Selector | None = None,
    **scope: Any,
) -> DriftResult:
    decision = make_decision(
        detector_id=detector_id,
        expectation=expectation,
        selector=selector or Selector(),
        scope=DecisionScope(**{"subscriptionIds": [HERE], **scope}),
    )
    claim = decision.claims[0].model_copy(update={"parameters": parameters or {}})
    return evaluate_decision(
        decision.model_copy(update={"claims": [claim]}), list(evidence), now=NOW + timedelta(hours=3)
    )


def verdicts(result: DriftResult) -> dict[str | None, Verdict]:
    """Resource name (None for the finding about the list as a whole) to verdict."""
    found = {f.resourceId and f.resourceId.rsplit("/", 1)[-1]: f.verdict for f in result.findings}
    assert len(found) == len(result.findings)  # one finding for each resource
    return found


def test_a_list_is_kept_as_rows_that_admit_what_they_do_not_carry():
    record = listed(row("hcwsamplestprod01"))
    assert resources_of(record) == []  # never mistaken for an export
    [resource] = listed_resources_of(record)
    assert resource.id == arm("hcwsamplestprod01").lower() and resource.type == STORAGE.lower()
    assert (resource.resourceGroup, resource.subscriptionId) == ("rg-hcw-sample-prod", HERE)
    assert set(resource.notCarried) == {"identity", "tags", "zones"}
    assert listed_resources_of(export(row("hcwsamplestprod01"))) == []
    for broken in ({"id": "/x", "type": "t"}, {"id": 1, "type": "t", "name": "n"}, "text"):
        with pytest.raises(IngestionError, match="lacks id, type or name"):
            listed(broken)


@pytest.mark.parametrize(
    ("detector_id", "expectation", "parameters"),
    [
        ("region-allowed", IN_CENTRAL, {}),
        ("type-allowed", Expectation(property="type", operator=Operator.NEQ, value=VAULT), {}),
        ("name-pattern", YES, {"patterns": ["hcwsample*"]}),
    ],
)
def test_names_types_and_regions_are_answered_from_the_list(detector_id, expectation, parameters):
    record = listed(row("hcwsamplestprod01"), row("other-kv", VAULT, "eastus2"))
    result = judge(detector_id, expectation, record, parameters=parameters)
    assert verdicts(result) == {"hcwsamplestprod01": S, "other-kv": C}
    assert all(f.evidenceIds == [record.evidenceId] for f in result.findings)
    assert [c.resourceId for c in result.contradictions] == [arm("other-kv", VAULT).lower()]
    assert result.summary.coverage == 1.0


@pytest.mark.parametrize(
    ("detector_id", "expectation", "parameters"),
    [
        ("tls-minimum", TLS_1_2, {}),
        ("private-endpoint-present", YES, {}),
        ("tag-required", Expectation(property="tag", operator=Operator.EXISTS), {"tag": "env"}),
        ("tag-required", Expectation(property="tag", operator=Operator.ABSENT), {"tag": "env"}),
    ],
)
def test_a_setting_is_not_known_from_a_list(detector_id, expectation, parameters):
    record = listed(row("hcwsamplestprod01"))
    result = judge(detector_id, expectation, record, parameters=parameters)
    [finding] = result.findings
    assert finding.verdict is U and finding.resourceId == arm("hcwsamplestprod01").lower()
    assert "name, type and region" in finding.unknownReason and finding.evidenceIds == [record.evidenceId]
    assert result.contradictions == [] and result.summary.score is None and result.summary.coverage == 0.0
    # a claim about other types is not about this resource, and does not lower the coverage
    elsewhere = judge(
        detector_id,
        expectation,
        record,
        parameters=parameters,
        selector=Selector(resourceTypes=["microsoft.sql/servers"]),
    )
    assert [f.verdict for f in elsewhere.findings] == [N] and elsewhere.summary.unknown == 0


def test_an_uploaded_export_answers_for_its_resource_whatever_the_order():
    exported = {**row("hcwsamplestprod01", location="eastus2"), "properties": {"minimumTlsVersion": "TLS1_2"}}
    records = [listed(row("hcwsamplestprod01"), row("hcwsamplestprod02"), hours=1), export(exported)]
    for order in (records, records[::-1]):
        assert verdicts(judge("tls-minimum", TLS_1_2, *order)) == {"hcwsamplestprod01": S, "hcwsamplestprod02": U}
        assert verdicts(judge("region-allowed", IN_CENTRAL, *order)) == {
            "hcwsamplestprod01": C,
            "hcwsamplestprod02": S,
        }


def test_a_newer_list_replaces_the_older_one():
    older = listed(row("hcwsamplestgone", location="eastus2"), row("hcwsamplestprod01"))
    newer = listed(row("hcwsamplestprod01"), hours=1)
    assert verdicts(judge("region-allowed", IN_CENTRAL, older)) == {"hcwsamplestgone": C, "hcwsamplestprod01": S}
    for order in ([older, newer], [newer, older]):
        assert verdicts(judge("region-allowed", IN_CENTRAL, *order)) == {"hcwsamplestprod01": S}  # deleted: not there
    # a newer list that was cut short may have left the resource out, so it replaces nothing
    cut = listed(row("hcwsamplestprod01"), hours=1, cut=True)
    assert verdicts(judge("region-allowed", IN_CENTRAL, older, cut)) == {
        "hcwsamplestgone": C,
        "hcwsamplestprod01": S,
        None: U,
    }


def test_a_list_that_was_cut_short_is_not_the_whole_answer():
    cut = listed(row("hcwsamplestprod01"), cut=True)
    result = judge("region-allowed", IN_CENTRAL, cut)
    assert verdicts(result) == {"hcwsamplestprod01": S, None: U} and result.summary.coverage == 0.5
    assert "not complete" in result.findings[-1].unknownReason
    assert verdicts(judge("region-allowed", IN_CENTRAL, listed(cut=True))) == {None: U}
    # a rule about settings does not know it either, and there may be more that the list never named
    assert verdicts(judge("tls-minimum", TLS_1_2, cut)) == {"hcwsamplestprod01": U, None: U}


def test_another_subscriptions_cut_short_list_does_not_matter():
    here = listed(row("hcwsamplestprod01"))
    there = listed(row("hcwsamplestelse", location="eastus2", subscription=OTHER), cut=True, subscription=OTHER)
    assert verdicts(judge("region-allowed", IN_CENTRAL, here, there)) == {"hcwsamplestprod01": S}
    both = judge("region-allowed", IN_CENTRAL, here, there, subscriptionIds=[HERE, OTHER])
    assert verdicts(both) == {"hcwsamplestprod01": S, "hcwsamplestelse": C, None: U}


def test_a_resource_group_scope_holds_for_listed_rows():
    record = listed(row("hcwsamplestprod01"), row("hcwsamplestdev01", location="eastus2", group="RG-hcw-sample-DEV"))
    result = judge("region-allowed", IN_CENTRAL, record, resourceGroupNames=["rg-HCW-sample-prod"])
    assert verdicts(result) == {"hcwsamplestprod01": S}
    nothing = judge("region-allowed", IN_CENTRAL, record, resourceGroupNames=["rg-hcw-sample-none"])
    assert verdicts(nothing) == {None: U}


def test_a_scope_by_tag_cannot_be_applied_to_a_list():
    record = listed(row("hcwsamplestprod01"), row("hcwsamplestprod02", location="eastus2"))
    for detector_id, expectation in (("region-allowed", IN_CENTRAL), ("tls-minimum", TLS_1_2)):
        result = judge(detector_id, expectation, record, tagSelectors={"env": "prod"})
        assert verdicts(result) == {"hcwsamplestprod01": U, "hcwsamplestprod02": U}
        assert all("does not carry its tags" in f.unknownReason for f in result.findings)
    # an export that carries the tags settles it: one in, one out
    tagged = export(
        {**row("hcwsamplestprod01"), "tags": {"env": "prod"}}, {**row("hcwsamplestprod02"), "tags": {"env": "dev"}}
    )
    assert verdicts(judge("region-allowed", IN_CENTRAL, record, tagged, tagSelectors={"env": "prod"})) == {
        "hcwsamplestprod01": S
    }


def test_an_old_list_is_no_evidence():
    record = listed(row("hcwsamplestprod01"), hours=-30)  # the claim takes evidence of the last 24 hours
    assert verdicts(judge("region-allowed", IN_CENTRAL, record)) == {None: U}


def test_a_terraform_plan_does_not_answer_for_what_the_list_observed():
    account = {
        "id": arm("hcwsamplestprod01"),
        "name": "hcwsamplestprod01",
        "resource_group_name": "rg-hcw-sample-prod",
        "location": "centralus",
        "tags": {},
    }
    planned = uploaded(
        EvidenceKind.TF_PLAN, plan_of(change_entry("azurerm_storage_account", "st", account, actions=("update",)))
    )
    assert verdicts(judge("region-allowed", IN_CENTRAL, planned)) == {"hcwsamplestprod01": S}
    there = listed(row("hcwsamplestprod01", location="eastus2"), hours=1)
    assert verdicts(judge("region-allowed", IN_CENTRAL, planned, there)) == {"hcwsamplestprod01": C}


def exported_account(name: str, tls: str = "TLS1_2", **where: str) -> dict[str, Any]:
    return {**row(name, **where), "properties": {"minimumTlsVersion": tls}}


def test_a_subscription_nobody_read_is_not_known_whatever_the_others_say():
    both = {"subscriptionIds": [HERE, OTHER.upper()]}
    here, there = listed(row("hcwsamplestprod01")), listed(subscription=OTHER)
    for detector_id, expectation, evidence in (
        ("region-allowed", IN_CENTRAL, [here]),
        ("tls-minimum", TLS_1_2, [here, export(exported_account("hcwsamplestprod01"))]),
    ):
        result = judge(detector_id, expectation, *evidence, **both)
        assert verdicts(result) == {"hcwsamplestprod01": S, None: U} and result.summary.coverage == 0.5
        assert "not every subscription" in result.findings[-1].unknownReason
        # an empty list is an answer, and a claim about one subscription does not wait for the other
        assert verdicts(judge(detector_id, expectation, *evidence, there, **both)) == {"hcwsamplestprod01": S}
        only_here = Selector(subscriptionIds=[HERE])
        assert verdicts(judge(detector_id, expectation, *evidence, selector=only_here, **both)) == {
            "hcwsamplestprod01": S
        }


@pytest.mark.parametrize(
    "more",
    [{"skip_token": "next"}, {"$skipToken": "next"}, {"count": 1, "total_records": 2}, {"count": 1, "totalRecords": 2}],
)
def test_an_export_that_was_cut_short_is_not_the_whole_answer(more):
    cut = uploaded(EvidenceKind.ARG_EXPORT, {"data": [exported_account("hcwsamplestprod01")], **more})
    assert cut.payload["truncated"] is True
    assert verdicts(judge("tls-minimum", TLS_1_2, cut)) == {"hcwsamplestprod01": S, None: U}
    # a whole list names what the export left out
    whole = listed(row("hcwsamplestprod01"), row("hcwsamplestprod02"))
    assert verdicts(judge("tls-minimum", TLS_1_2, cut, whole)) == {"hcwsamplestprod01": S, "hcwsamplestprod02": U}
    complete = uploaded(EvidenceKind.ARG_EXPORT, {"data": [exported_account("a")], "count": 1, "total_records": 1})
    assert "truncated" not in complete.payload


def test_what_was_deleted_since_the_export_no_longer_counts():
    address = row("hcw-sample-pip-01", "Microsoft.Network/publicIPAddresses")
    server = row("hcw-sample-sql-01", "Microsoft.Sql/servers")
    database = {
        **server,
        "id": server["id"] + "/databases/db1",
        "type": "Microsoft.Sql/servers/databases",
        "name": "db1",
    }
    lock = {
        **server,
        "id": server["id"] + "/providers/Microsoft.Authorization/locks/l1",
        "type": "x/locks",
        "name": "l1",
    }
    group = {**server, "id": server["id"].split("/providers/")[0], "type": "x/resourcegroups", "name": "g1"}
    never = Expectation(property="type", operator=Operator.NEQ, value="microsoft.network/publicipaddresses")
    before = export(address, server, database, lock, group)
    assert verdicts(judge("type-allowed", never, before))["hcw-sample-pip-01"] is C
    # the server is still there, so its database is; a lock and a group are never in the list and say nothing by it
    after = verdicts(judge("type-allowed", never, before, listed(server, hours=1)))
    assert after == {"hcw-sample-sql-01": S, "db1": S, "l1": S, group["id"].rsplit("/", 1)[-1].lower(): S}
    empty = groups("rg-hcw-sample-prod", hours=1)
    assert "db1" not in verdicts(judge("type-allowed", never, before, listed(hours=1), empty))
    # an older list, or one that was cut short, deletes nothing
    for no_proof in (listed(server, hours=-1), listed(server, hours=1, cut=True)):
        assert verdicts(judge("type-allowed", never, before, no_proof))["hcw-sample-pip-01"] is C


def test_a_resource_in_a_group_the_reading_did_not_see_still_counts():
    """An identity that may read one resource group gets a list of that group, as if there were no other."""
    address = row("hcw-sample-pip-01", "Microsoft.Network/publicIPAddresses", group="rg-hcw-sample-other")
    never = Expectation(property="type", operator=Operator.NEQ, value="microsoft.network/publicipaddresses")
    seen = listed(row("hcwsamplestprod01"), hours=1)
    for later in ([seen], [listed(hours=1)], [seen, groups("rg-hcw-sample-prod", hours=1)]):
        assert verdicts(judge("type-allowed", never, export(address), *later))["hcw-sample-pip-01"] is C
    assert "hcw-sample-pip-01" not in verdicts(
        judge("type-allowed", never, export(address), seen, groups("RG-hcw-sample-other", hours=1))
    )


@pytest.mark.parametrize("by_hand", [{"collectionRunId": None}, {"group": True}])
def test_the_list_of_one_group_is_not_the_whole_subscription(by_hand):
    address = row("hcw-sample-pip-01", "Microsoft.Network/publicIPAddresses")
    never = Expectation(property="type", operator=Operator.NEQ, value="microsoft.network/publicipaddresses")
    one = listed(row("hcwsamplestprod01"), hours=1)
    if by_hand.pop("group", False):
        asked = {**one.provenance.parametersRedacted, "resource-group": "sha256:x"}
        by_hand["provenance"] = one.provenance.model_copy(update={"parametersRedacted": asked})
    one = one.model_copy(update=by_hand)
    assert verdicts(judge("type-allowed", never, export(address), one)) == {
        "hcw-sample-pip-01": C,
        "hcwsamplestprod01": S,
        None: U,
    }
    # a whole reading makes up for it
    assert None not in verdicts(judge("type-allowed", never, one, listed(row("hcwsamplestprod01"))))


def test_a_claim_about_subscriptions_the_decision_does_not_name_waits_for_them_all():
    here = listed(row("hcwsamplestprod01"))
    both = Selector(subscriptionIds=[HERE, OTHER])
    assert verdicts(judge("region-allowed", IN_CENTRAL, here, selector=both, subscriptionIds=[])) == {
        "hcwsamplestprod01": S,
        None: U,
    }
    assert verdicts(
        judge("region-allowed", IN_CENTRAL, here, selector=Selector(subscriptionIds=[HERE]), subscriptionIds=[])
    ) == {"hcwsamplestprod01": S}


def test_a_cut_export_over_several_subscriptions_leaves_all_of_them_in_doubt():
    rows = [exported_account("a"), {**exported_account("b"), "id": arm("b", subscription=OTHER)}]
    cut = ingest(
        kind=EvidenceKind.ARG_EXPORT,
        evidence_class=EvidenceClass.IMPORTED,
        payload={"data": rows, "skip_token": "next"},
        subject=Subject(scope=ScopeKind.TENANT),
        provenance=SourceProvenance(sourceType=SourceType.UPLOAD),
        authenticated=False,
        now=NOW,
    )
    assert cut.subject.subscriptionId is None, "the first row does not say what was asked"
    there = {"subscriptionIds": [OTHER]}
    assert verdicts(judge("tls-minimum", TLS_1_2, cut, **there)) == {"b": S, None: U}
    everywhere = {"subscriptionIds": [HERE, OTHER]}
    assert None in verdicts(judge("tls-minimum", TLS_1_2, cut, listed(row("a")), **everywhere))
    lists = (listed(row("a")), listed(row("b", subscription=OTHER), subscription=OTHER))
    assert None not in verdicts(judge("tls-minimum", TLS_1_2, cut, *lists, **everywhere))
    assert None in verdicts(judge("tls-minimum", TLS_1_2, cut, *lists, subscriptionIds=[])), (
        "about every subscription there is"
    )


def test_a_name_filter_ignores_the_case_as_azure_does():
    found = judge("region-allowed", IN_CENTRAL, listed(row("app-prod-1")), selector=Selector(nameGlobs=["App-Prod-*"]))
    assert verdicts(found) == {"app-prod-1": S}


def tls_account(name: str, version: str, **more: Any) -> dict[str, Any]:
    return {**row(name), "properties": {"minimumTlsVersion": version}, **more}


def ledger_for(detector_id: str, expectation: Expectation, **scope: Any):
    """A ledger with one decision, and what adds evidence to it and checks at an hour."""
    ledger = InMemoryLedger()
    decision = make_decision(
        detector_id=detector_id,
        expectation=expectation,
        selector=Selector(),
        scope=DecisionScope(**{"subscriptionIds": [HERE], **scope}),
    )
    ledger.add_decision(decision)

    def check(hours: int, *evidence: Evidence) -> DriftResult:
        for record in evidence:
            ledger.add_evidence(record)
        at = NOW + timedelta(hours=hours)
        return ledger.record(evaluate_decision(decision, ledger.evidence_for(decision, now=at), now=at))

    return ledger, check


def test_a_problem_nobody_looked_at_again_stays_open_when_its_evidence_runs_out():
    ledger, check = ledger_for("tls-minimum", TLS_1_2)
    check(0, export(tls_account("a", "TLS1_0")))
    result = check(25, export(tls_account("b", "TLS1_2"), hours=20))
    assert verdicts(result) == {"b": S}
    assert [c.resourceId for c in ledger.open_contradictions()] == [arm("a").lower()]
    assert check(26, export(tls_account("a", "TLS1_2"), hours=26)) and ledger.open_contradictions() == []


def test_a_problem_of_a_deleted_resource_closes_even_when_nothing_else_is_left():
    never = Expectation(property="type", operator=Operator.NEQ, value=STORAGE.lower())
    ledger, check = ledger_for("type-allowed", never, resourceGroupNames=["rg-hcw-sample-prod"])
    check(0, listed(row("a")))
    assert len(ledger.open_contradictions()) == 1
    # its group is not in what was read: closed to the reader, or gone. Nobody can say, so it stays
    check(1, listed(hours=1), groups("rg-hcw-sample-other", hours=1))
    assert len(ledger.open_contradictions()) == 1
    check(2, listed(hours=2), groups("rg-hcw-sample-prod", hours=2))
    assert ledger.open_contradictions() == []


def test_the_newest_record_decides_whether_a_resource_is_in_scope():
    inside, outside = (
        export(tls_account("a", "TLS1_0", tags={"env": env}), hours=hours) for env, hours in (("prod", 0), ("dev", 1))
    )
    back = export(tls_account("a", "TLS1_0", tags={"env": "prod"}), hours=2)
    scope = {"tagSelectors": {"env": "prod"}}
    assert verdicts(judge("tls-minimum", TLS_1_2, inside, **scope)) == {"a": C}
    assert C not in verdicts(judge("tls-minimum", TLS_1_2, inside, outside, **scope)).values()
    assert verdicts(judge("tls-minimum", TLS_1_2, inside, outside, back, **scope)) == {"a": C}
