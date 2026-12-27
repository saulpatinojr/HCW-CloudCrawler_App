"""JSON lines to stderr through one guarded writer. Counts, durations, flags and allowed words only."""

from __future__ import annotations

import json
import logging
import sys
import time
from enum import StrEnum
from typing import Any

from cloud_crawler_core.redaction import VisitorDataError, assert_no_visitor_data, scrub

# httpx2 and httpcore2 are the HTTP client of the hosted Azure MCP connection; their own log lines name addresses.
QUIET_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpx2", "httpcore2", "mcp", "sse_starlette")

_silent = False


class Word(StrEnum):
    """The fixed words this edition adds to log events: the `http` mode and the error codes in `mcp_host/errors.py` (ADR
    0008), and what keeping the records and reading on a timer report. The guard (`assert_no_visitor_data`) accepts a
    string only when it is on the engine's list of allowed words, or a member of an enumeration, which is a closed set
    by construction. These words are an enumeration here because the engine's list is not this edition's to change;
    nothing else can be logged through it, since `word` passes every other value on unchanged for the guard to judge."""

    HTTP = "http"
    SERVER_UNREACHABLE = "server_unreachable"
    SERVER_TIMEOUT = "server_timeout"
    SERVER_AUTH = "server_auth"
    IDENTITY_UNAVAILABLE = "identity_unavailable"
    # keeping the records, and the timed reading (records.py, schedule.py)
    RECORDS_LOADED = "records_loaded"
    RECORDS_SAVED = "records_saved"
    RECORDS_UNREADABLE = "records_unreadable"
    RECORDS_UNAVAILABLE = "records_unavailable"
    RECORDS_CONFLICT = "records_conflict"
    RECORDS_TOO_LARGE = "records_too_large"
    SCHEDULED_READ = "scheduled_read"


_WORDS = {member.value: member for member in Word}


def word(value: Any) -> Any:
    """`value` as a `Word` when it is one of this edition's fixed words; otherwise `value` itself, untouched, so the
    guard still refuses anything that is neither an allowed word nor a member of a closed set."""
    return _WORDS.get(value, value) if isinstance(value, str) else value


def configure(*, silent: bool) -> None:
    global _silent
    _silent = silent
    for name in QUIET_LOGGERS:
        logger = logging.getLogger(name)
        logger.handlers = [logging.NullHandler()]
        logger.propagate = False
        logger.setLevel(logging.CRITICAL + 1)


def _write(event: dict[str, Any]) -> None:
    scrubbed = event.pop("scrubbed", None)
    exception = event.pop("exception", None)
    assert_no_visitor_data(event)
    if exception is not None:
        if not (isinstance(exception, str) and exception.isidentifier()):
            raise VisitorDataError("exception must be a class name")
        event["exception"] = exception
    if scrubbed is not None:
        event["scrubbed"] = scrub(str(scrubbed))
    if _silent:
        return
    sys.stderr.write(json.dumps(event, separators=(",", ":"), default=str) + "\n")
    sys.stderr.flush()


def log_event(event: str, **fields: Any) -> None:
    _write({"ts": round(time.time(), 3), "event": event, **fields})


def log_exception(event: str, exc: BaseException, *, message: bool = False, **fields: Any) -> None:
    """Logs the exception's class name; its text only when `message=True`, reserved for text this application wrote."""
    record: dict[str, Any] = {
        "ts": round(time.time(), 3),
        "event": event,
        "error": True,
        **fields,
        "exception": type(exc).__name__,
    }
    if message:
        record["scrubbed"] = str(exc)
    _write(record)
