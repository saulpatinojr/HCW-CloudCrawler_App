"""`tls-minimum`, `https-only`, `customer-managed-key`, `type-allowed` and `name-pattern`: what each supports, what it
contradicts, and that a property which is absent or malformed is unknown, never a default."""

from __future__ import annotations

from typing import Any

import pytest
from cloud_crawler_core.detectors import get_detector
from cloud_crawler_core.models import DriftFinding, Expectation, NormalizedResource, Operator, Selector, Verdict
from core_fixtures import NOW, make_decision

STORAGE = "microsoft.storage/storageaccounts"
SQL = "microsoft.sql/servers"
COSMOS = "microsoft.documentdb/databaseaccounts"
EVENTS = "microsoft.eventhub/namespaces"
BUS = "microsoft.servicebus/namespaces"
SITE = "microsoft.web/sites"
AI = "microsoft.cognitiveservices/accounts"
VAULT = "microsoft.keyvault/vaults"
YES = Expectation(property="answer", operator=Operator.EQ, value=True)
TLS_1_2 = Expectation(property="tls", operator=Operator.GTE, value=1.2)
S, C, U, N = Verdict.SUPPORTED, Verdict.CONTRADICTED, Verdict.UNKNOWN, Verdict.NOT_APPLICABLE


def judge(
    detector_id: str,
    rtype: str,
    properties: dict[str, Any] | None = None,
    *,
    expectation: Expectation = YES,
    parameters: dict[str, Any] | None = None,
    name: str = "hcw-sample-x",
) -> DriftFinding:
    decision = make_decision(detector_id=detector_id, expectation=expectation, selector=Selector())
    claim = decision.claims[0].model_copy(update={"parameters": parameters or {}})
    row = NormalizedResource(id="/x", type=rtype, name=name, properties=properties or {})
    [finding] = get_detector(detector_id).evaluate(claim, [row], evidence_ids=["ev_1"], now=NOW)
    assert (finding.unknownReason is not None) is (finding.verdict is U)  # an unknown always says why
    return finding


@pytest.mark.parametrize(
    ("rtype", "name", "value", "verdict"),
    [
        (STORAGE, "minimumTlsVersion", "TLS1_2", S),  # the three spellings of 1.2
        (SQL, "minimalTlsVersion", "1.2", S),
        (COSMOS, "minimalTlsVersion", "Tls12", S),
        (EVENTS, "minimumTlsVersion", "1.3", S),
        (BUS, "minimumTlsVersion", "1.1", C),
        (STORAGE, "minimumTlsVersion", "TLS1_0", C),
        (SQL, "minimalTlsVersion", "1.0", C),
        (COSMOS, "minimalTlsVersion", "Tls11", C),
        (COSMOS, "minimalTlsVersion", "Tls", C),  # how Cosmos DB says 1.0
        (STORAGE, "minimumTlsVersion", None, U),
        (STORAGE, "minimumTlsVersion", 1.2, U),
        (STORAGE, "minimumTlsVersion", "", U),
        (STORAGE, "minimumTlsVersion", "TLS1_2_or_later", U),
        (STORAGE, "minimalTlsVersion", "TLS1_2", U),  # another service's property name
        (VAULT, "minimumTlsVersion", "1.2", N),
    ],
)
def test_tls_minimum(rtype, name, value, verdict):
    finding = judge("tls-minimum", rtype, {name: value}, expectation=TLS_1_2)
    assert finding.verdict is verdict
    if verdict is S:
        assert finding.observed["tls"] >= 1.2


def test_tls_minimum_absent_is_unknown_even_for_a_claim_that_wants_little():
    any_version = Expectation(property="tls", operator=Operator.LTE, value=1.0)
    assert judge("tls-minimum", STORAGE, {}, expectation=any_version).verdict is U


@pytest.mark.parametrize(
    ("rtype", "properties", "verdict"),
    [
        (STORAGE, {"supportsHttpsTrafficOnly": True}, S),
        (STORAGE, {"supportsHttpsTrafficOnly": False}, C),
        (SITE, {"httpsOnly": True}, S),
        (SITE, {"httpsOnly": False}, C),
        (SITE, {}, U),
        (SITE, {"httpsOnly": "true"}, U),
        (SITE, {"supportsHttpsTrafficOnly": True}, U),
        (VAULT, {"httpsOnly": True}, N),
    ],
)
def test_https_only(rtype, properties, verdict):
    assert judge("https-only", rtype, properties).verdict is verdict


@pytest.mark.parametrize(
    ("rtype", "properties", "verdict"),
    [
        (STORAGE, {"encryption": {"keySource": "Microsoft.Keyvault"}}, S),
        (STORAGE, {"encryption": {"keySource": "Microsoft.Storage"}}, C),
        (AI, {"encryption": {"keySource": "Microsoft.KeyVault"}}, S),
        (AI, {"encryption": {"keySource": "Microsoft.CognitiveServices"}}, C),
        (AI, {}, U),
        (STORAGE, {"encryption": "Microsoft.Keyvault"}, U),
        (STORAGE, {"encryption": {"keySource": "somewhere else"}}, U),
        (COSMOS, {"keyVaultKeyUri": "https://hcw-sample-kv.vault.azure.net/keys/k"}, S),
        (COSMOS, {}, U),  # Azure's own key and an export that dropped the property look the same
        (COSMOS, {"keyVaultKeyUri": ""}, U),
        (VAULT, {}, N),
    ],
)
def test_customer_managed_key(rtype, properties, verdict):
    finding = judge("customer-managed-key", rtype, properties)
    assert finding.verdict is verdict
    assert "vault.azure.net" not in str(finding.observed)  # that there is a key, not where it is


@pytest.mark.parametrize(
    ("operator", "value", "verdict"),
    [
        (Operator.IN, ["Microsoft.Storage/storageAccounts", VAULT], S),
        (Operator.IN, [VAULT], C),
        (Operator.NEQ, "Microsoft.Network/publicIPAddresses", S),
        (Operator.NEQ, "Microsoft.Storage/storageAccounts", C),
    ],
)
def test_type_allowed(operator, value, verdict):
    expectation = Expectation(property="type", operator=operator, value=value)
    assert judge("type-allowed", STORAGE, expectation=expectation).verdict is verdict


@pytest.mark.parametrize(
    ("patterns", "name", "verdict"),
    [
        (["hcw-*"], "HCW-Sample-1", S),
        (["HCW-*"], "hcw-sample-1", S),
        (["rg-*", "hcw-????"], "hcw-prod", S),
        (["hcw-????"], "hcw-production", C),
        (["sample"], "hcw-sample-1", C),  # the whole name, not a part of it
    ],
)
def test_name_pattern(patterns, name, verdict):
    finding = judge("name-pattern", VAULT, parameters={"patterns": patterns}, name=name)
    assert finding.verdict is verdict and finding.observed["reading"] == name


@pytest.mark.parametrize("patterns", [None, "hcw-*", [], [""], ["  "], [1], ["x"] * 51, ["x" * 201]])
def test_name_pattern_refuses_bad_patterns(patterns):
    with pytest.raises(ValueError, match="the parameter patterns"):
        judge("name-pattern", VAULT, parameters={} if patterns is None else {"patterns": patterns})


@pytest.mark.parametrize(
    ("detector_id", "operator", "value", "message"),
    [
        ("tls-minimum", Operator.GTE, "1.2", "takes a number"),
        ("tls-minimum", Operator.GTE, True, "takes a number"),
        ("type-allowed", Operator.IN, VAULT, "takes a list"),
        ("https-only", Operator.EQ, "yes", "eq/neq"),
        ("customer-managed-key", Operator.EXISTS, None, "eq/neq"),
        ("name-pattern", Operator.IN, ["hcw-*"], "eq/neq"),
    ],
)
def test_an_expectation_the_detector_cannot_answer_is_refused(detector_id, operator, value, message):
    expectation = Expectation(property="p", operator=operator, value=value)
    with pytest.raises(ValueError, match=message):
        judge(detector_id, STORAGE, expectation=expectation, parameters={"patterns": ["*"]})
