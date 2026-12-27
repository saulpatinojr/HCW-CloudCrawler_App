"""Keeping the ledger across a restart: in one file on this computer, or in one blob in Azure Storage.

What is kept is what the ledger holds: decisions, answers, findings and evidence that was already redacted. Never a
token. Azure Storage is reached with the appliance's managed identity over plain HTTPS: no key, no SAS, no SDK.

The rule both ways is that kept records are never lost silently:

- **Reading.** Records that exist but cannot be read stop the start. The appliance never begins empty beside them,
  because its first save would replace them. Storage that does not answer, or does not let the identity in yet (a new
  role can take minutes to work), is asked again for `START_SECONDS` first.
- **Saving.** A save that fails keeps the change in memory, says so in the log and in `/api/health`, and is tried
  again every minute, at the next change and at shutdown.
- **Two copies at once** (Azure runs the old and the new one side by side during an update). Every write names the
  version it replaces, and storage refuses it (412) when another copy wrote since. This copy then reads what the other
  one wrote and adds its own changes, record by record. What checks wrote is settled by rule. When people changed the
  *same* record in both, the one stored first stands, and `/api/health` counts the other (`changesOverruled`) so that
  the page can say so.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import tempfile
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Protocol

import httpx2
from cloud_crawler_core.ledger import InMemoryLedger, contradiction_key
from cloud_crawler_core.models import ContradictionResolution

from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.mcp_host.errors import IDENTITY_UNAVAILABLE, HostError
from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens
from cloud_crawler_appliance.security import logging as logs

# The kept records are there, but are not records this version can use.
UNREADABLE = "records_unreadable"
# The file or the storage account did not do what was asked: no answer, no access, no such container, disk full.
UNAVAILABLE = "records_unavailable"
# Another copy wrote since this one last read.
CONFLICT = "records_conflict"
TOO_LARGE = "records_too_large"
MESSAGES = {
    UNREADABLE: "the kept records exist but cannot be read, so the appliance does not start over them",
    UNAVAILABLE: "the place the records are kept in cannot be used",
    CONFLICT: "another copy of the appliance changed the same records",
    TOO_LARGE: "the records are larger than the appliance keeps",
    IDENTITY_UNAVAILABLE: "the managed identity gave no token for the place the records are kept in",
}

STORAGE_AUDIENCE = "https://storage.azure.com/"
STORAGE_VERSION = "2023-11-03"
STORAGE_CONNECT_SECONDS = 5
STORAGE_TOTAL_SECONDS = 20  # one request, whole
# Read into memory at start, so never written larger either.
# A save holds the ledger a few times over: at this size the process was measured at 350 MB, of the container's 1 GiB.
MAX_RECORDS_BYTES = 32 * 1024 * 1024
# Under the 120 seconds the deployment's start-up probe allows.
START_SECONDS = 90
START_RETRY_SECONDS = 5
SAVE_TRIES = 3
RETRY_SECONDS = 60  # between two tries of a save that failed, when nothing else changes meanwhile


class RecordsError(RuntimeError):
    """A fixed code and a fixed sentence; never an address, a path or an answer's text."""

    def __init__(self, code: str) -> None:
        super().__init__(MESSAGES[code])
        self.code = code


class Store(Protocol):
    kept: str  # the word /api/health shows

    async def read(self) -> bytes | None:
        """What is kept, or None when nothing was kept yet."""

    async def write(self, content: bytes) -> None:
        """Replace it, unless someone else wrote since the last `read` or `write` here (`records_conflict`)."""


class FileRecords:
    kept = "file"

    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._seen: tuple[int, int] | None = None
        self._writing = threading.Lock()  # a cancelled save leaves its thread writing: the next one waits for it

    def _now(self) -> tuple[int, int] | None:
        try:
            found = self._path.stat()
        except FileNotFoundError:
            return None
        return found.st_mtime_ns, found.st_size

    async def read(self) -> bytes | None:
        try:
            if not self._path.parent.is_dir():
                raise RecordsError(UNAVAILABLE)
            self._seen = self._now()
            if self._seen is None:
                return None
            if self._seen[1] > MAX_RECORDS_BYTES:
                raise RecordsError(TOO_LARGE)
            return await asyncio.to_thread(self._path.read_bytes)
        except OSError:
            raise RecordsError(UNAVAILABLE) from None

    async def write(self, content: bytes) -> None:
        try:
            await asyncio.to_thread(self._replace_alone, content)
        except OSError:
            raise RecordsError(UNAVAILABLE) from None

    def _replace_alone(self, content: bytes) -> None:
        with self._writing:
            self._replace(content)

    def _replace(self, content: bytes) -> None:
        """Written beside it, then swapped in one step: a stop half-way leaves the old records whole. mkstemp makes the
        file readable by its owner only."""
        if self._now() != self._seen:
            raise RecordsError(CONFLICT)
        handle, name = tempfile.mkstemp(dir=self._path.parent, prefix=self._path.name + ".")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, self._path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(name)
            raise
        self._seen = self._now()


class BlobRecords:
    kept = "azure-storage"

    def __init__(
        self, url: str, tokens: ManagedIdentityTokens, *, transport: httpx2.AsyncBaseTransport | None = None
    ) -> None:
        self._url = url
        self._tokens = tokens
        self._transport = transport  # tests hand in a fake storage account; nothing else uses it
        self._etag: str | None = None

    def __repr__(self) -> str:  # never the address
        return "BlobRecords()"

    async def read(self) -> bytes | None:
        status, headers, body = await self._request("GET", {})
        # "No such blob" is a first start. "No such container" or account is not: something is missing.
        if status == 404 and headers.get("x-ms-error-code") == "BlobNotFound":
            self._etag = None
            return None
        if status != 200 or not headers.get("etag"):
            raise RecordsError(UNAVAILABLE)
        self._etag = headers["etag"]
        return body

    async def write(self, content: bytes) -> None:
        only_if = {"If-Match": self._etag} if self._etag else {"If-None-Match": "*"}
        headers = {**only_if, "x-ms-blob-type": "BlockBlob", "Content-Type": "application/json"}
        status, answer, _ = await self._request("PUT", headers, content)
        if status in (409, 412):
            raise RecordsError(CONFLICT)
        if status != 201 or not answer.get("etag"):
            raise RecordsError(UNAVAILABLE)
        self._etag = answer["etag"]

    async def _request(
        self, method: str, headers: dict[str, str], content: bytes | None = None
    ) -> tuple[int, Mapping[str, str], bytes]:
        """One request; a 401 is answered with a fresh token, once."""
        try:
            answer = await self._send(method, headers, content, await self._tokens.get())
            if answer[0] == 401:
                answer = await self._send(method, headers, content, await self._tokens.get(fresh=True))
            return answer
        except HostError as exc:
            raise RecordsError(exc.code) from None
        except httpx2.HTTPError, httpx2.InvalidURL, OSError:  # OSError includes TimeoutError
            raise RecordsError(UNAVAILABLE) from None

    async def _send(
        self, method: str, headers: dict[str, str], content: bytes | None, token: str
    ) -> tuple[int, Mapping[str, str], bytes]:
        timeout = httpx2.Timeout(STORAGE_TOTAL_SECONDS, connect=STORAGE_CONNECT_SECONDS)
        # No proxy from the environment and no redirect: either would be handed the token.
        async with (
            httpx2.AsyncClient(
                transport=self._transport, timeout=timeout, trust_env=False, follow_redirects=False
            ) as client,
            asyncio.timeout(STORAGE_TOTAL_SECONDS),
            client.stream(
                method,
                self._url,
                content=content,
                headers={**headers, "Authorization": f"Bearer {token}", "x-ms-version": STORAGE_VERSION},
            ) as response,
        ):
            body = bytearray()
            if response.status_code == 200:  # the body of a refusal is never read
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_RECORDS_BYTES:
                        raise RecordsError(TOO_LARGE)
            return response.status_code, response.headers, bytes(body)


def store_for(settings: Settings, env: Mapping[str, str] | None = None) -> Store | None:
    """Where the settings keep the records, or None for memory only. Nothing is opened here."""
    if settings.records_file:
        return FileRecords(settings.records_file)
    if settings.records_blob_url:
        tokens = ManagedIdentityTokens(
            audience=STORAGE_AUDIENCE, client_id=settings.records_identity_client_id, env=env
        )
        return BlobRecords(settings.records_blob_url, tokens)
    return None


def _checked(content: bytes) -> dict[str, Any]:
    """The kept records as data, or `records_unreadable`."""
    try:
        data = json.loads(content)
        InMemoryLedger().load(data)
    except ValueError, RecursionError:
        raise RecordsError(UNREADABLE) from None
    return data


def _both_changed(name: str, mine: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any] | None:
    """The one that counts of a record both copies changed. None: no rule can say, people said two different things."""
    if name == "contradictions":  # written by checks alone: closed is closed, otherwise the later check knows better
        closed = [record for record in (theirs, mine) if record["resolvedAt"]]
        return closed[0] if closed else max(theirs, mine, key=lambda record: record["lastSeenAt"])
    if name == "proposals":  # a check updates an open one; a person's answer counts for more, and so does its closing
        for weaker in ("open", "expired"):
            if weaker in (theirs["status"], mine["status"]):
                return theirs if mine["status"] == weaker != theirs["status"] else mine
    return None


IN_USE = ("draft", "proposed", "accepted")


def _drop_asked_twice(result: dict[str, Any], theirs: dict[str, Any]) -> None:
    """Both copies found the same thing for the first time and each opened a record of its own. One is enough: this
    copy's goes."""
    evaluated = set(result.get("evaluatedProposals", ()))
    for name, is_open, what in (
        (
            "contradictions",
            lambda r: not r["resolvedAt"],
            lambda r: contradiction_key(r["claimId"], r["resourceId"], r["observed"]),
        ),
        (
            "proposals",
            lambda r: r["status"] == "open" and r["proposalId"] in evaluated,
            lambda r: (r["decisionId"], r["kind"], *r["claimIds"]),
        ),
    ):
        table = result.get(name, {})
        there = {what(record): key for key, record in table.items() if key in theirs[name] and is_open(record)}
        for key in [k for k, r in table.items() if k not in theirs[name] and is_open(r) and what(r) in there]:
            dropped = table.pop(key)
            kept = there[what(dropped)]
            if name == "contradictions":  # a person's answer to the earlier one is an answer to both
                first = min(dropped["firstSeenAt"], table[kept]["firstSeenAt"], key=datetime.fromisoformat)
                table[kept] = {**table[kept], "firstSeenAt": first}


def _settle_replaced(result: dict[str, Any], theirs: dict[str, Any], overruled: set[str]) -> None:
    """Accepting a decision changes two records, it and the one it replaces, and each was merged by itself. Neither may
    be left replaced by a decision that is not in use, nor in use next to the one that replaced it."""
    decisions = result["decisions"]
    for key, decision in list(decisions.items()):
        by = decision["supersededBy"]
        if by in overruled and decisions[by]["status"] != "accepted" and key in theirs["decisions"]:
            if decision["acceptedAt"]:  # perhaps in this copy: that stands, only its replacement does not
                decisions[key] = {**decision, "status": "accepted", "supersededBy": None}
            else:
                decisions[key] = theirs["decisions"][key]
            # What was closed with it is open again. What a person answered stays answered.
            for name, field, closed in (
                ("contradictions", "resolution", ContradictionResolution.DECISION_CHANGED.value),
                ("proposals", "status", "expired"),
            ):
                for k, record in theirs[name].items():
                    if record["decisionId"] == key and result[name].get(k, record)[field] == closed:
                        result[name][k] = record
    for decision in list(decisions.values()):
        for key in decision["supersedes"] if decision["status"] == "accepted" else ():
            if key in decisions and decisions[key]["status"] in IN_USE:
                old = decisions[key]
                closed = {"status": "superseded", "supersededBy": decision["decisionId"], "version": old["version"] + 1}
                decisions[key] = {**old, **closed}


def _close_what_is_not_in_use(result: dict[str, Any], now: str) -> None:
    """A check in one copy may have opened something about a decision that a person took out of use in the other."""
    unused = {key for key, decision in result["decisions"].items() if decision["status"] not in IN_USE}
    for key, record in result["contradictions"].items():
        if record["decisionId"] in unused and not record["resolvedAt"]:
            closed = {"resolvedAt": now, "resolution": ContradictionResolution.DECISION_CHANGED.value}
            result["contradictions"][key] = {**record, **closed}
    for key, record in result["proposals"].items():
        if record["decisionId"] in unused and record["status"] == "open":
            result["proposals"][key] = {**record, "status": "expired"}


def _put_back_what_is_cited(result: dict[str, Any], *places: dict[str, Any]) -> None:
    """One copy dropped evidence that nothing cited there, while the other was judging on it."""
    evidence = result["evidence"]
    citing = [
        *result["findings"].values(),
        *result["proposals"].values(),
        *(c for c in result["contradictions"].values() if not c["resolvedAt"]),
    ]
    for key in {key for record in citing for key in record["evidenceIds"]} - evidence.keys():
        held = next((place["evidence"][key] for place in places if key in place["evidence"]), None)
        if held is not None:
            evidence[key] = held
    result["evidence"] = dict(sorted(evidence.items()))


def merged(base: dict[str, Any], mine: dict[str, Any], theirs: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """`theirs` with what changed between `base` and `mine` put into it, and how many of those changes could not be: a
    record that people changed differently in both copies stays as `theirs` has it, because that was stored first."""
    result: dict[str, Any] = {}
    overruled: set[str] = set()
    for name, table in mine.items():
        if isinstance(table, list):  # ids that are only ever added
            result[name] = sorted({*table, *theirs[name]})
        elif not isinstance(table, dict):
            result[name] = table
        else:
            old, other = base[name], theirs[name]
            records = dict(other)
            for key in table.keys() | old.keys():
                now, there = table.get(key), other.get(key)
                if now == old.get(key) or now == there:
                    continue  # not changed here, or to the same thing
                if now is None:
                    if there == old.get(key):
                        records.pop(key, None)
                elif there is None or there == old.get(key):
                    records[key] = now
                elif isinstance(now, list):  # a decision's past checks, only ever added: those of both copies count
                    both = [*there, *(check for check in now if check not in there)]
                    records[key] = sorted(both, key=lambda check: check["evaluatedAt"])
                elif (settled := _both_changed(name, now, there)) is not None:
                    records[key] = settled
                else:
                    overruled.add(key)
            # The engine reads evidence oldest first, and the ids sort by the time they were made.
            result[name] = dict(sorted(records.items()))
    # An answer that gave way must not be shown as the one that counts.
    for key, answer in list(result.get("approvals", {}).items()):
        if answer["proposalId"] in overruled and key not in theirs["approvals"]:
            del result["approvals"][key]
    _drop_asked_twice(result, theirs)
    _settle_replaced(result, theirs, overruled)
    _close_what_is_not_in_use(result, datetime.now(UTC).isoformat())
    _put_back_what_is_cited(result, mine, theirs, base)
    return result, len(overruled)


class Records:
    """The ledger and the place it is kept in. `save` never raises: a failed save is a state, not an exception."""

    def __init__(
        self,
        ledger: InMemoryLedger,
        store: Store | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._ledger = ledger
        self._store = store
        self._sleep = sleep
        self._stored: bytes | None = None  # what the store holds, as far as this copy knows
        self._unsure: set[bytes] = set()  # hashes of writes that got no answer, so may have arrived
        # Another copy wrote and its records are not merged in yet. Nothing is written until they are: reading them
        # already moved the store on to that version, so it would no longer refuse.
        self._behind = False
        self._saving = asyncio.Lock()
        self.changing = asyncio.Lock()  # held while a tool changes the ledger, and while a save copies or merges it
        self.kept = store.kept if store else "memory"
        self.save_failed = False
        self.overruled = 0  # changes made here that gave way to what another copy had stored first

    async def keep_trying(self) -> None:
        """Runs until it is cancelled: a save that failed is made up for even when nobody changes anything."""
        while True:
            await self._sleep(RETRY_SECONDS)
            if self.save_failed:
                await self.save()

    async def load(self) -> None:
        """Take over what is kept. Raises when there is something that cannot be used: the appliance must not start."""
        if self._store is None:
            return
        give_up = time.monotonic() + START_SECONDS
        while True:
            try:
                content = await self._store.read()
                break
            except RecordsError as exc:
                if exc.code == TOO_LARGE or self.kept == "file" or time.monotonic() > give_up:
                    raise
                await self._sleep(START_RETRY_SECONDS)
        if content is not None:
            self._ledger.load(await asyncio.to_thread(_checked, content))
            self._stored = content
        logs.log_event(
            logs.Word.RECORDS_LOADED, found=content is not None, decisions=len(self._ledger.decisions), status="ok"
        )

    async def save(self) -> None:
        if self._store is None:
            return
        async with self._saving:
            try:
                for _ in range(SAVE_TRIES):
                    if await self._save_once(self._store):
                        break
                else:
                    raise RecordsError(CONFLICT)
            except Exception as exc:  # noqa: BLE001 - the change is in memory; the caller's answer must not fail for this
                self.save_failed = True
                code = exc.code if isinstance(exc, RecordsError) else "internal_error"
                logs.log_event(logs.Word.RECORDS_SAVED, status=logs.word(code), error=True)
                return
            self.save_failed = False

    def _content(self) -> bytes:
        return json.dumps(self._ledger.dump(), separators=(",", ":")).encode()

    async def _save_once(self, store: Store) -> bool:
        """False when another copy wrote first: its records are merged in by then, and the save is tried again."""
        if self._behind:
            await self._take_in_the_other_copy(store)
        async with self.changing:
            self._ledger.prune(datetime.now(UTC))
            content = await asyncio.to_thread(self._content)  # off the event loop: this can be megabytes
            if len(content) > MAX_RECORDS_BYTES:  # then without the week that expired evidence is kept for looking back
                self._ledger.prune(datetime.now(UTC), keep_expired=timedelta(0))
                content = await asyncio.to_thread(self._content)
        if content == self._stored:
            return True
        if len(content) > MAX_RECORDS_BYTES:
            raise RecordsError(TOO_LARGE)
        await asyncio.to_thread(_checked, content)  # never write what the next start would refuse
        digest = sha256(content).digest()
        self._unsure.add(digest)
        try:
            await store.write(content)
        except RecordsError as exc:
            if exc.code != CONFLICT:
                raise
            self._unsure.discard(digest)
            await self._take_in_the_other_copy(store)
            return False
        self._stored = content
        self._unsure.clear()
        logs.log_event(logs.Word.RECORDS_SAVED, status="ok", bytes=len(content))
        return True

    async def _take_in_the_other_copy(self, store: Store) -> None:
        self._behind = True
        content = await store.read()
        if content is None:  # someone removed it; what is in memory is all there is, and it is written afresh
            self._stored = None
            self._behind = False
            return
        theirs = await asyncio.to_thread(_checked, content)
        if sha256(content).digest() in self._unsure:
            base = theirs  # not another copy: an earlier write of this one that arrived after all
        else:
            base = json.loads(self._stored) if self._stored else InMemoryLedger().dump()
        async with self.changing:  # no await in here, so nothing changes between the copy and the load
            both, overruled = merged(base, self._ledger.dump(), theirs)
            self._ledger.load(both)
            self._stored = content
            self._behind = False
        if overruled:
            self.overruled += overruled
            logs.log_event(logs.Word.RECORDS_SAVED, status=logs.Word.RECORDS_CONFLICT, records=overruled, error=True)
