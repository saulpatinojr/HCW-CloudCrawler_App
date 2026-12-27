"""`tls-minimum`, `https-only` and `customer-managed-key`: how data is protected on the way and at rest.

The property names and values are those of the ARM templates (Microsoft Learn, retrieved 2026-12-26). Each service
spells its TLS version in its own way (`TLS1_2`, `1.2`, `Tls12`), so the reading is a number: `gte 1.2` claims 1.2 or
newer. An absent property is unknown, never a default: the defaults differ by service and by year of creation.
A Terraform row carries none of these yet, so it answers unknown."""

from __future__ import annotations

import re
from typing import Any

from cloud_crawler_core.detectors.base import Detector, Reader, Reading
from cloud_crawler_core.models import NormalizedResource

_TLS = re.compile(r"(?:tls)?\s*(\d)[._]?(\d)", re.IGNORECASE)


def _tls(name: str) -> Reader:
    def read(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
        value = resource.properties.get(name)
        if isinstance(value, str):
            if value.lower() == "tls":  # how Cosmos DB says 1.0
                return Reading(True, 1.0)
            match = _TLS.fullmatch(value.strip())
            if match:
                return Reading(True, float(f"{match[1]}.{match[2]}"))
        return Reading(None, value, f"properties.{name} is absent or carries no version")

    return read


TLS_MINIMUM = Detector(
    detector_id="tls-minimum",
    version="1.0.0",
    question="What is the oldest TLS version the resource accepts?",
    readers={
        "microsoft.storage/storageaccounts": _tls("minimumTlsVersion"),
        "microsoft.sql/servers": _tls("minimalTlsVersion"),
        "microsoft.documentdb/databaseaccounts": _tls("minimalTlsVersion"),
        "microsoft.eventhub/namespaces": _tls("minimumTlsVersion"),
        "microsoft.servicebus/namespaces": _tls("minimumTlsVersion"),
    },
    valued=True,
)


def _flag(name: str) -> Reader:
    def read(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
        value = resource.properties.get(name)
        if not isinstance(value, bool):
            return Reading(None, value, f"properties.{name} is absent")
        return Reading(value, value)

    return read


HTTPS_ONLY = Detector(
    detector_id="https-only",
    version="1.0.0",
    question="Does the resource refuse connections that are not encrypted?",
    readers={
        "microsoft.storage/storageaccounts": _flag("supportsHttpsTrafficOnly"),
        "microsoft.web/sites": _flag("httpsOnly"),
    },
)


def key_source(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
    encryption = resource.properties.get("encryption")
    value = encryption.get("keySource") if isinstance(encryption, dict) else None
    known = {"microsoft.keyvault": True, "microsoft.storage": False, "microsoft.cognitiveservices": False}
    answer = known.get(value.lower()) if isinstance(value, str) else None
    return Reading(answer, value, None if answer is not None else "properties.encryption.keySource is absent")


def cosmos_key(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
    # Azure leaves the property out when it holds the key itself, and so does an export that dropped it.
    uri = resource.properties.get("keyVaultKeyUri")
    if isinstance(uri, str) and uri:
        return Reading(True, "key vault")
    return Reading(None, None, "properties.keyVaultKeyUri is absent")


CUSTOMER_MANAGED_KEY = Detector(
    detector_id="customer-managed-key",
    version="1.0.0",
    question="Is the data encrypted with a key of your own?",
    readers={
        "microsoft.storage/storageaccounts": key_source,
        "microsoft.cognitiveservices/accounts": key_source,
        "microsoft.documentdb/databaseaccounts": cosmos_key,
    },
)
