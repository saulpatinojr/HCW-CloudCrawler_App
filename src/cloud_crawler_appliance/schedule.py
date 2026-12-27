"""Reading Azure on a timer (`CC_READ_EVERY_HOURS`): the subscriptions of `CC_WEB_SUBSCRIPTION_IDS`, read the way
`collection_run_azure` reads them, then every accepted decision checked against what came back."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from cloud_crawler_core.ledger import InMemoryLedger

from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_host import AzureMcpHost, HostError, collect
from cloud_crawler_appliance.mcp_server import evaluate
from cloud_crawler_appliance.records import Records
from cloud_crawler_appliance.security import logging as logs


def first_wait(ledger: InMemoryLedger, every: timedelta, now: datetime) -> timedelta:
    """How long until the first read: none when the newest one is older than `every`, or there is none."""
    newest = max((e.retrievedAt for e in ledger.evidence.values() if e.collectionRunId), default=None)
    return max(timedelta(0), min(every, newest + every - now)) if newest else timedelta(0)


async def read_once(
    settings: Settings, ledger: InMemoryLedger, host: AzureMcpHost, records: Records, reading: asyncio.Lock
) -> None:
    async with reading, host:
        for subscription in settings.web_subscription_ids:
            run = await collect(
                host,
                ledger,
                subscription_id=subscription,
                trigger="schedule",
                actor_hash=None,
                max_rows=settings.max_rows,
                observed_ttl=timedelta(hours=settings.evidence_ttl_hours),
            )
            logs.log_event(
                logs.Word.SCHEDULED_READ,
                evidence=run.summary.get("evidence", 0),
                rows=run.summary.get("rows", 0),
                errors=len(run.errors),
            )
    async with records.changing:
        for decision in ledger.list_decisions(status="accepted"):
            evaluate(ledger, decision)
            await asyncio.sleep(0)  # let requests in between two decisions
        ledger.prune(datetime.now(UTC))


async def read_on_a_timer(
    settings: Settings, ledger: InMemoryLedger, host: AzureMcpHost, records: Records, reading: asyncio.Lock
) -> None:
    """Runs until it is cancelled. A round that fails is logged, and the next one comes at its usual time."""
    every = timedelta(hours=settings.read_every_hours)
    wait = first_wait(ledger, every, datetime.now(UTC))
    while True:
        await asyncio.sleep(wait.total_seconds())
        wait = every
        try:
            await read_once(settings, ledger, host, records, reading)
        except HostError as exc:
            logs.log_event(logs.Word.SCHEDULED_READ, status=logs.word(exc.code), error=True)
        except Exception as exc:  # noqa: BLE001 - one bad round must not end the timer; the class name is logged
            logs.log_exception(logs.Word.SCHEDULED_READ, exc)
        await records.save()
