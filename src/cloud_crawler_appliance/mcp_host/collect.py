"""The standard collection sequence (website proposal, section 10.2): `subscription_list` -> `group_list` ->
`advisor_recommendation_list` (what is open in each of Advisor's five categories, then the service retirements of the
next two years) -> `policy_assignment_list` -> `group_resource_list` for every group, kept as one list. Each result is
ingested as observed evidence under one collection run. A tool that fails is recorded in the run as an error code and
the sequence continues; nothing is retried, nothing is written to Azure."""

from __future__ import annotations

import time
from collections.abc import Collection
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from cloud_crawler_core.ids import new_id
from cloud_crawler_core.ingest import observations_of
from cloud_crawler_core.ledger import InMemoryLedger
from cloud_crawler_core.models import CollectionRun, Evidence, RunSource, ScopeKind, SourceType, Subject

from cloud_crawler_appliance.mcp_host.errors import SERVER_TIMEOUT
from cloud_crawler_appliance.mcp_host.host import (
    AzureMcpHost,
    HostError,
    ToolResult,
    evidence_from_result,
    observed_payload,
)

RETIREMENT_WINDOW_DAYS = 730
ADVISOR_CATEGORIES = ("HighAvailability", "Security", "Cost", "Performance", "OperationalExcellence")
MOST_ROWS = 100  # the most Advisor gives in one answer; an answer that left some out says so
GROUP_RESOURCE_LIST = "group_resource_list"
# One question for each group adds up. Past this the list is kept as far as it got and marked as cut short, so that the
# whole run stays inside the 240 seconds Container Apps allows one request.
RESOURCES_SECONDS = 100


def standard_sequence(subscription_id: str, now: datetime) -> list[tuple[str, dict]]:
    horizon = (now.astimezone(UTC) + timedelta(days=RETIREMENT_WINDOW_DAYS)).date().isoformat()
    return [
        ("subscription_list", {}),
        ("group_list", {"subscription": subscription_id}),
        *(
            (
                "advisor_recommendation_list",
                {"subscription": subscription_id, "category": category, "status": "New", "top": MOST_ROWS},
            )
            for category in ADVISOR_CATEGORIES
        ),
        (
            "advisor_recommendation_list",
            {
                "subscription": subscription_id,
                "sub-category": "ServiceUpgradeAndRetirement",
                "retirement-date": f"le:{horizon}",
                "top": MOST_ROWS,
            },
        ),
        ("policy_assignment_list", {"subscription": subscription_id}),
    ]


async def collect(
    host: AzureMcpHost,
    ledger: InMemoryLedger,
    *,
    subscription_id: str,
    trigger: str = "operator",
    actor_hash: str | None = None,
    max_rows: int = 5_000,
    now: datetime | None = None,
    observed_ttl: timedelta | None = None,
    partly_read: Collection[str] = (),
) -> CollectionRun:
    """`partly_read`: the subscriptions of which the identity may read some resource groups only. Azure then lists those
    as if there were no others, so every answer about one of them is kept as cut short."""
    started = now or datetime.now(UTC)
    run_id = new_id("run")
    sources: list[RunSource] = []
    errors: list[str] = []
    evidence_count = 0
    row_count = 0
    groups: list[str] = []

    def keep(result: ToolResult) -> Evidence:
        nonlocal evidence_count, row_count
        record = evidence_from_result(
            result,
            identity_mode=host.identity_mode,
            now=started,
            collection_run_id=run_id,
            max_rows=max_rows,
            actor_hash=actor_hash,
            ttl_override=observed_ttl,
        )
        if observations_of(record) is None:
            # Every tool in the sequence answers with rows. An answer none could be read from is reported as
            # a failure, never "ok, 0 rows": that would read as "Azure has nothing here".
            raise HostError("tool_error", f"{result.tool} gave a result that could not be read")
        if subscription_id.lower() in partly_read:
            record.payload["truncated"] = True
        ledger.add_evidence(record)
        rows = len(record.payload["rows"])
        evidence_count += 1
        row_count += rows
        sources.append(
            RunSource(
                sourceType=SourceType.AZURE_MCP, tool=result.tool, itemCount=rows, evidenceIds=[record.evidenceId]
            )
        )
        return record

    def missed(tool: str, exc: HostError) -> None:
        errors.append(exc.code)
        sources.append(RunSource(sourceType=SourceType.AZURE_MCP, tool=tool, status=exc.code))

    groups_read = False
    for tool, arguments in standard_sequence(subscription_id, started):
        try:
            record = keep(await host.call(tool, arguments))
        except HostError as exc:
            missed(tool, exc)
            continue
        if tool == "group_list":
            groups_read = True
            groups = [row["name"] for row in record.payload["rows"]]
    try:
        if not groups_read:
            raise HostError("tool_error", "the resource groups could not be read, so neither could what is in them")
        result, problem = await _resources(host, subscription_id, groups)
        keep(result)
        if problem is not None:
            missed(GROUP_RESOURCE_LIST, problem)
    except HostError as exc:
        missed(GROUP_RESOURCE_LIST, exc)
    return CollectionRun(
        runId=run_id,
        startedAt=started,
        finishedAt=datetime.now(UTC) if now is None else started,
        trigger=trigger,
        identityMode=host.identity_mode,
        scope=Subject(scope=ScopeKind.SUBSCRIPTION, subscriptionId=subscription_id.lower()),
        sources=sources,
        errors=errors,
        summary={"evidence": evidence_count, "rows": row_count, "errors": len(errors)},
    )


async def _resources(
    host: AzureMcpHost, subscription_id: str, groups: list[str]
) -> tuple[ToolResult, HostError | None]:
    """Every group's list as one answer for the subscription, and what went wrong if it is not the whole list."""
    arguments = {"subscription": subscription_id}
    if not groups:
        return ToolResult(GROUP_RESOURCE_LIST, arguments, {"resources": []}, "", "", "", ""), None
    until = time.monotonic() + RESOURCES_SECONDS
    rows: list = []
    last: ToolResult | None = None
    problem: HostError | None = None
    for group in groups:
        if time.monotonic() > until:
            problem = HostError(SERVER_TIMEOUT, "there was no time left to read every resource group")
            break
        try:
            result = await host.call(GROUP_RESOURCE_LIST, {**arguments, "resource-group": group})
            payload = observed_payload(result)
            if result.is_error or not isinstance(payload, dict) or not isinstance(payload.get("resources"), list):
                raise HostError("tool_error", "a resource group could not be read")
        except HostError as exc:
            problem = exc
            continue
        rows += payload["resources"]
        last = result
    if last is None:
        raise problem or HostError("tool_error", "no resource group could be read")
    whole = {"resources": rows, "areResultsTruncated": problem is not None}
    return replace(last, arguments=arguments, structured=whole, text=""), problem
