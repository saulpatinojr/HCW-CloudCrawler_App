"""Reading Azure on a timer (`CC_READ_EVERY_HOURS`): the subscriptions of `CC_WEB_SUBSCRIPTION_IDS`, read the way
`collection_run_azure` reads them, then every accepted decision checked against what came back."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from cloud_crawler_core.ledger import InMemoryLedger

from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_host import AzureMcpHost, HostError, collect
from cloud_crawler_appliance.mcp_server import evaluate
from cloud_crawler_appliance.records import Records
from cloud_crawler_appliance.security import logging as logs


def first_wait(ledger: InMemoryLedger, subscriptions: tuple[str, ...], every: timedelta, now: datetime) -> timedelta:
    """How long until the first read: none when a subscription was last read longer than `every` ago, or never."""
    newest: dict[str, datetime] = {}
    for record in ledger.evidence.values():
        if record.collectionRunId:
            key = (record.subject.subscriptionId or "").lower()
            newest[key] = max(record.retrievedAt, newest.get(key, record.retrievedAt))
    read = [newest.get(s.lower()) for s in subscriptions]
    due = [at + every - now for at in read if at is not None]
    return max(timedelta(0), min(every, *due)) if due and len(due) == len(read) else timedelta(0)


async def read_once(
    settings: Settings, ledger: InMemoryLedger, host: AzureMcpHost, records: Records, reading: asyncio.Lock
) -> bool:
    """True when Azure answered everything. The decisions are checked either way: what was read before may have run out
    since, and their last verdicts must not stand on it."""
    try:
        whole = await _read(settings, ledger, host, reading)
    finally:
        if not _cancelled():
            await _check(ledger, records)
    return whole


def _cancelled() -> bool:
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


async def _read(settings: Settings, ledger: InMemoryLedger, host: AzureMcpHost, reading: asyncio.Lock) -> bool:
    whole = True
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
                partly_read=settings.partly_read_subscription_ids,
            )
            logs.log_event(
                logs.Word.SCHEDULED_READ,
                evidence=run.summary.get("evidence", 0),
                rows=run.summary.get("rows", 0),
                errors=len(run.errors),
            )
            whole = whole and not run.errors
    return whole


async def _check(ledger: InMemoryLedger, records: Records) -> None:
    async with records.changing:
        for decision in ledger.list_decisions(status="accepted"):
            evaluate(ledger, decision)
            await asyncio.sleep(0)  # let requests in between two decisions
        ledger.prune(datetime.now(UTC))


async def read_on_a_timer(
    settings: Settings,
    ledger: InMemoryLedger,
    host: AzureMcpHost,
    records: Records,
    reading: asyncio.Lock,
    last: dict[str, Any] | None = None,
) -> None:
    """Runs until it is cancelled. A round that fails is logged, and the next one comes at its usual time. `last` is
    told when each round ended and whether it got everything, for the page."""
    last = {} if last is None else last
    every = timedelta(hours=settings.read_every_hours)
    wait = first_wait(ledger, settings.web_subscription_ids, every, datetime.now(UTC))
    while True:
        await asyncio.sleep(wait.total_seconds())
        wait = every
        whole = False
        try:
            whole = await read_once(settings, ledger, host, records, reading)
        except HostError as exc:
            logs.log_event(logs.Word.SCHEDULED_READ, status=logs.word(exc.code), error=True)
        except Exception as exc:  # noqa: BLE001 - one bad round must not end the timer; the class name is logged
            logs.log_exception(logs.Word.SCHEDULED_READ, exc)
        last.update(at=datetime.now(UTC).isoformat(), whole=whole)
        await records.save()
