"""The governance detectors: `tag-required`, `sku-allowed`, `region-allowed`, `type-allowed` and
`name-pattern`. Each valued one reads one value
from any resource and the claim's expectation compares it (`exists`, `in`, `eq`, `neq`, ...; `base.compare`).

- `tag-required` takes the parameter `tag` (the tag name, matched case-insensitively as Azure does) and reads its
  value, `None` when the tag is missing (a row that lists `tags` in `notCarried` answers unknown). `exists` claims
  the tag is present; `in [...]` claims its value is one of the allowed ones.
- `sku-allowed` reads `sku.name` (or `sku.tier` with the parameter `field: tier`); a resource without a SKU answers
  unknown, because the export cannot say which SKU a SKU-less type runs.
- `region-allowed` reads `location`; `in [...]` claims the region is allowed. `global` resources carry `global`.
- `type-allowed` reads the resource type: `in [...]` claims only these types exist, `neq` that one never does.
- `name-pattern` is a yes/no detector: does the name match one of the patterns in the parameter `patterns` (`*` and `?`
  as in a file search, letter case ignored)?

The last three need only a name, a type and a region, so they answer from a plain list of resources too.
"""

from __future__ import annotations

import fnmatch
from typing import Any

from cloud_crawler_core.detectors.base import ANY_TYPE, Detector, Reading, not_carried, tag_of
from cloud_crawler_core.models import NormalizedResource


def tag_value(resource: NormalizedResource, parameters: dict[str, Any]) -> Reading:
    name = parameters.get("tag")
    if not isinstance(name, str) or not name:
        return Reading(None, None, "the claim parameter tag (the tag name) is required")
    unsaid = not_carried(resource, "tags")
    if unsaid is not None:
        return unsaid
    return Reading(True, tag_of(resource, name))


def _check_tag(parameters: dict[str, Any]) -> str | None:
    name = parameters.get("tag")
    return None if isinstance(name, str) and name.strip() else "the parameter tag (the tag name) is required"


TAG_REQUIRED = Detector(
    detector_id="tag-required",
    version="1.0.0",
    question="What is the value of the required tag?",
    readers={ANY_TYPE: tag_value},
    valued=True,
    parameter_check=_check_tag,
    parameters=("tag",),
)


def sku_value(resource: NormalizedResource, parameters: dict[str, Any]) -> Reading:
    field = parameters.get("field", "name")
    if field not in ("name", "tier"):
        return Reading(None, None, "the claim parameter field must be name or tier")
    value = resource.sku.get(field)
    if not isinstance(value, str) or not value:
        return Reading(None, value, f"sku.{field} is absent")
    return Reading(True, value)


def _check_sku(parameters: dict[str, Any]) -> str | None:
    return None if parameters.get("field", "name") in ("name", "tier") else "the parameter field must be name or tier"


SKU_ALLOWED = Detector(
    detector_id="sku-allowed",
    version="1.0.0",
    question="Which SKU does the resource run?",
    readers={ANY_TYPE: sku_value},
    valued=True,
    parameter_check=_check_sku,
    parameters=("field",),
)


def region_value(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
    if not resource.location:
        return Reading(None, None, "location is absent")
    return Reading(True, resource.location)


REGION_ALLOWED = Detector(
    detector_id="region-allowed",
    version="1.0.0",
    question="Which region is the resource in?",
    readers={ANY_TYPE: region_value},
    valued=True,
    from_list=True,
)


def type_value(resource: NormalizedResource, _: dict[str, Any]) -> Reading:
    return Reading(True, resource.type)


TYPE_ALLOWED = Detector(
    detector_id="type-allowed",
    version="1.0.0",
    question="What type of resource is it?",
    readers={ANY_TYPE: type_value},
    valued=True,
    from_list=True,
)


def name_matches(resource: NormalizedResource, parameters: dict[str, Any]) -> Reading:
    name = resource.name.lower()
    return Reading(any(fnmatch.fnmatchcase(name, p.lower()) for p in parameters["patterns"]), resource.name)


def _check_patterns(parameters: dict[str, Any]) -> str | None:
    patterns = parameters.get("patterns")
    if (
        isinstance(patterns, list)
        and 0 < len(patterns) <= 50
        and all(isinstance(p, str) and 0 < len(p.strip()) <= 200 for p in patterns)
    ):
        return None
    return "the parameter patterns (a list of 1 to 50 name patterns such as rg-*) is required"


NAME_PATTERN = Detector(
    detector_id="name-pattern",
    version="1.0.0",
    question="Does the name follow the naming convention?",
    readers={ANY_TYPE: name_matches},
    parameter_check=_check_patterns,
    from_list=True,
    parameters=("patterns",),
)
