"""Three hosts behind one interface: `StdioAzureMcpHost` starts the real server as a child process (the development
model); `RecordedAzureMcpHost` replays fictional results from JSON recordings (tests, demonstrations, and the shape
the website hands the lab edition); `HttpAzureMcpHost` calls a hosted server over streamable HTTP, signed in to with
the appliance's own managed identity (ADR 0008). `evidence_from_result` is the result-to-evidence mapping all three
share: observed evidence of kind `azure-mcp-result`, provenance naming the tool, server, version and protocol, the
request parameters as hashes, and the subject taken from the request's subscription."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
from cloud_crawler_core.hashing import sha256_text
from cloud_crawler_core.ingest import ingest
from cloud_crawler_core.models import (
    Evidence,
    EvidenceClass,
    EvidenceKind,
    IdentityMode,
    ScopeKind,
    SourceProvenance,
    SourceType,
    Subject,
)
from cloud_crawler_core.normalize import IngestionError
from mcp.client import Client

from cloud_crawler_appliance.mcp_host.contract import ALLOWED_TOOLS, PIN, is_pinned_version, server_params
from cloud_crawler_appliance.mcp_host.errors import (
    OVERLOADED,
    SERVER_AUTH,
    SERVER_TIMEOUT,
    SERVER_UNREACHABLE,
    SERVER_VERSION,
    HostError,
)
from cloud_crawler_appliance.mcp_host.identity import ManagedIdentityTokens
from cloud_crawler_appliance.security import logging as logs

WILDCARD = "*"


@dataclass(frozen=True)
class ToolResult:
    tool: str
    arguments: dict[str, Any]
    structured: Any
    text: str
    server_name: str
    server_version: str
    protocol_version: str
    is_error: bool = False


def _check_allowed(tool: str) -> None:
    if tool not in ALLOWED_TOOLS:
        raise HostError("tool_not_allowed", f"{tool} is not on the host's allow-list")


class AzureMcpHost:
    """The interface: `async with host: result = await host.call(tool, arguments)`."""

    identity_mode: IdentityMode = IdentityMode.NONE
    mode: str = "off"
    auth: str = ""  # only the HTTP host has a choice here; `/api/health` reads it

    async def __aenter__(self) -> AzureMcpHost:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResult:
        raise NotImplementedError


class StdioAzureMcpHost(AzureMcpHost):
    """The development model: Azure MCP as a child process over stdio, authenticating with the developer's own
    credential chain. Nothing passes through the appliance but tool calls and results."""

    mode = "stdio"

    def __init__(self, env: dict[str, str] | None = None, *, read_timeout_seconds: float = 180) -> None:
        self._params = server_params(env)
        self._timeout = read_timeout_seconds
        self._client: Client | None = None

    async def __aenter__(self) -> StdioAzureMcpHost:
        client = Client(self._params, read_timeout_seconds=self._timeout)
        await client.__aenter__()
        info = client.server_info
        if info is None or not is_pinned_version(info.version):
            await client.__aexit__(None, None, None)
            raise HostError("server_version", f"Azure MCP Server is not {PIN}")
        self._client = client
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client is not None:
            await self._client.__aexit__(None, None, None)
            self._client = None

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResult:
        _check_allowed(tool)
        if self._client is None:
            raise HostError("not_open", "the host is not open")
        result = await self._client.call_tool(tool, arguments)
        info = self._client.server_info
        return ToolResult(
            tool=tool,
            arguments=dict(arguments),
            structured=result.structured_content,
            text="".join(getattr(c, "text", "") for c in result.content),
            server_name=info.name if info else "",
            server_version=info.version if info else "",
            protocol_version=self._client.protocol_version or "",
            is_error=bool(result.is_error),
        )


# The version the HTTP host offers in `initialize`. The server answers with the version it will speak, and that
# answer is what later requests carry and what evidence records.
HANDSHAKE_PROTOCOL_VERSION = "2025-11-25"
PROTOCOL_VERSION_HEADER = "MCP-Protocol-Version"
# Wait this long, once, before a second try at opening the connection when nothing answered at all.
OPEN_RETRY_DELAY_SECONDS = 1.0
# One answer is one tool result. This bounds what is read into memory before `max_rows` is applied at ingest.
MAX_ANSWER_BYTES = 32 * 1024 * 1024
# The appliance holds one connection, used by one run at a time. A second run waits this long for the first to
# finish, then answers `overloaded` instead of waiting without limit.
BUSY_WAIT_SECONDS = 5.0
# What the server says about itself is kept in evidence and sent back in a header, so its shape is checked.
_PROTOCOL_VERSION = re.compile(r"\d{4}-\d{2}-\d{2}")
MAX_SERVER_NAME_CHARS = 200
# Server-sent events end a line with CR LF, LF or CR, and nothing else (the HTML standard, "Parsing an event
# stream"). `str.splitlines` would also split on characters that may sit inside a JSON string.
_EVENT_LINE_END = re.compile(r"\r\n|\n|\r")


class _NoAnswer(HostError):
    """Nothing answered at all (refused, dropped, never connected). The one failure an open is tried again for."""


class _UnusableAnswer(Exception):
    """A `2xx` answer that is not a JSON-RPC result for the request. Named by the caller: `server_version` when the
    host was opening, `tool_error` for a tool call."""


def _not_a_number(name: str) -> Any:
    # `NaN` and `Infinity` are not JSON. Python's parser accepts them unless told otherwise.
    raise ValueError(name)


def _loads(text: str) -> Any:
    return json.loads(text, parse_constant=_not_a_number)


def _message_for(body: bytes, content_type: str, request_id: int) -> dict[str, Any]:
    """The JSON-RPC message that answers `request_id`, from a JSON body or from a server-sent event stream (lines
    starting `data:`; one event may span several of them)."""
    candidates: list[Any] = []
    try:
        text = body.decode("utf-8").removeprefix("\ufeff")  # a leading byte-order mark is allowed and dropped
        if content_type.startswith("text/event-stream"):
            data: list[str] = []
            for line in [*_EVENT_LINE_END.split(text), ""]:
                if line.startswith("data:"):
                    data.append(line[5:].removeprefix(" "))
                elif not line and data:
                    candidates.append(_loads("\n".join(data)))
                    data = []
        else:
            candidates.append(_loads(text))
    except ValueError, RecursionError:
        # RecursionError: an answer nested thousands of levels deep, which the parser gives up on.
        raise _UnusableAnswer from None
    for message in candidates:
        if isinstance(message, dict) and message.get("id") == request_id and isinstance(message.get("result"), dict):
            return message["result"]
    raise _UnusableAnswer


class HttpAzureMcpHost(AzureMcpHost):
    """The hosted model (ADR 0008): Azure MCP Server 3.0.0 in its own container, called over streamable HTTP. The
    server is stateless over HTTP, so every request is one `POST` that stands alone.

    What it sends: `initialize` when it opens, then `tools/call` for tools on the allow-list. With
    `auth="managed-identity"` each request carries a token for the Azure MCP application, asked from the
    container's identity endpoint (`identity.py`); the token never leaves memory.

    What it tries twice, and only these: opening, after one second, when nothing answered at all; and a request
    answered `401`, after asking for a fresh token. A `401` means the server refused the request before running it,
    so sending it again cannot run a tool twice. A tool call the server may have run is never sent again.

    What is bounded: one request, from sending it to the last byte of its answer, takes at most the read timeout;
    and a second run waits `BUSY_WAIT_SECONDS` for the first to finish, then answers `overloaded`.

    Every failure is a `HostError` with a fixed code (`errors.py`). Its log events carry a code, a count and a
    duration; never the address, the audience, a token, an argument or a result."""

    mode = "http"

    def __init__(
        self,
        url: str,
        *,
        auth: str = "managed-identity",
        tokens: ManagedIdentityTokens | None = None,
        connect_timeout_seconds: float = 5,
        read_timeout_seconds: float = 180,
        transport: httpx2.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        busy_wait_seconds: float = BUSY_WAIT_SECONDS,
    ) -> None:
        if (auth == "managed-identity") != (tokens is not None):
            raise ValueError("managed-identity needs a token source, and none must not have one")
        self.auth = auth
        self.identity_mode = IdentityMode.MANAGED_IDENTITY if tokens is not None else IdentityMode.NONE
        self._url = url
        self._tokens = tokens
        self._timeout = httpx2.Timeout(
            read_timeout_seconds, connect=connect_timeout_seconds, pool=connect_timeout_seconds
        )
        # The per-read timeout above restarts with every chunk, so a server that sends a few bytes now and then
        # would never trip it. This one is for the whole request: sent, answered and read.
        self._request_seconds = float(read_timeout_seconds)
        self._busy_wait_seconds = busy_wait_seconds
        self._transport = transport  # tests hand in a fake server; nothing else uses it
        self._sleep = sleep
        self._client: httpx2.AsyncClient | None = None
        self._ids = 0
        self._server_name = ""
        self._server_version = ""
        self._protocol_version = ""
        # One run at a time: the appliance holds one host, and two runs must not close each other's connection.
        self._busy = asyncio.Lock()

    def __repr__(self) -> str:  # never the address
        return "HttpAzureMcpHost()"

    @classmethod
    def from_settings(
        cls,
        settings: Any,
        env: Mapping[str, str] | None = None,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        identity_transport: httpx2.AsyncBaseTransport | None = None,
    ) -> HttpAzureMcpHost:
        tokens = None
        if settings.azmcp_auth == "managed-identity":
            tokens = ManagedIdentityTokens(
                audience=settings.azmcp_audience,
                client_id=settings.azmcp_identity_client_id,
                env=env,
                transport=identity_transport,
            )
        return cls(
            settings.azmcp_url,
            auth=settings.azmcp_auth,
            tokens=tokens,
            connect_timeout_seconds=settings.azmcp_connect_timeout_seconds,
            read_timeout_seconds=settings.azmcp_read_timeout_seconds,
            transport=transport,
        )

    async def __aenter__(self) -> HttpAzureMcpHost:
        started = time.monotonic()
        try:
            async with asyncio.timeout(self._busy_wait_seconds):
                await self._busy.acquire()
        except TimeoutError:
            self._log(opened=False, status=OVERLOADED, attempts=0, started=started)
            raise HostError(OVERLOADED, "another collection run is using the Azure MCP connection") from None
        attempts = 0
        try:
            # trust_env=False: requests never go through a proxy named in the environment, which would be handed
            # the token. Redirects are not followed, so the token is never sent to another address.
            self._client = httpx2.AsyncClient(
                transport=self._transport, timeout=self._timeout, trust_env=False, follow_redirects=False
            )
            while True:
                attempts += 1
                try:
                    # `_request` asks for the token before it sends anything: no token, nothing reaches the server.
                    info = await self._initialize()
                    break
                except _NoAnswer:
                    if attempts > 1:
                        raise
                    await self._sleep(OPEN_RETRY_DELAY_SECONDS)
            server = info.get("serverInfo")
            version = server.get("version") if isinstance(server, dict) else None
            if not is_pinned_version(version):
                raise HostError(SERVER_VERSION, f"Azure MCP Server is not {PIN}")
            protocol = info.get("protocolVersion")
            name = server.get("name", "")
            if (
                not isinstance(protocol, str)
                or _PROTOCOL_VERSION.fullmatch(protocol) is None
                or not isinstance(name, str)
                or len(name) > MAX_SERVER_NAME_CHARS
                or not name.isprintable()
            ):
                # A server that describes itself in a shape Azure MCP Server 3.0.0 never uses is not shown to be it.
                raise HostError(SERVER_VERSION, f"Azure MCP Server is not {PIN}")
            self._server_version = version
            self._server_name = name
            self._protocol_version = protocol
        except BaseException as exc:
            try:
                await self._close()
            finally:
                self._busy.release()
            if isinstance(exc, HostError):
                self._log(opened=False, status=exc.code, attempts=attempts, started=started)
            raise
        self._log(opened=True, status="ok", attempts=attempts, started=started)
        return self

    async def __aexit__(self, *exc: object) -> None:
        try:
            await self._close()
        finally:
            self._busy.release()  # whatever closing did, the next run must not wait for this one forever

    async def _close(self) -> None:
        client, self._client = self._client, None
        self._protocol_version = ""
        if client is not None:
            await client.aclose()

    def _log(self, *, status: str, started: float, **fields: Any) -> None:
        logs.log_event(
            "azure_mcp_call", status=logs.word(status), ms=round((time.monotonic() - started) * 1000), **fields
        )

    async def _initialize(self) -> dict[str, Any]:
        try:
            return await self._request(
                "initialize",
                {
                    "protocolVersion": HANDSHAKE_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "cloud-crawler-appliance", "version": "1"},
                },
            )
        except _UnusableAnswer:
            # A server that does not identify itself cannot be shown to be the pinned version.
            raise HostError(SERVER_VERSION, f"Azure MCP Server is not {PIN}") from None

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """One JSON-RPC request, and its result. A `401` is answered by asking for a fresh token and sending the
        request once more; nothing else is sent twice from here."""
        if self._client is None:
            raise HostError("not_open", "the host is not open")
        self._ids += 1
        request_id = self._ids
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        headers = {"Accept": "application/json, text/event-stream"}
        if self._protocol_version:
            headers[PROTOCOL_VERSION_HEADER] = self._protocol_version
        token = await self._tokens.get() if self._tokens is not None else None
        status, content_type, body = await self._post(payload, headers, token)
        if status == 401 and self._tokens is not None:
            token = await self._tokens.get(fresh=True)
            status, content_type, body = await self._post(payload, headers, token)
        if status in (401, 403):
            raise HostError(SERVER_AUTH, "Azure MCP Server refused the appliance's sign-in")
        if not 200 <= status < 300:
            # Something answered, but not the Azure MCP Server with a result: a gateway error or a wrong path.
            raise HostError(SERVER_UNREACHABLE, "Azure MCP Server could not be reached")
        return _message_for(body, content_type, request_id)

    async def _post(
        self, payload: dict[str, Any], headers: dict[str, str], token: str | None
    ) -> tuple[int, str, bytes]:
        assert self._client is not None  # noqa: S101 # nosec B101 - _request checked it
        if token is not None:
            headers = {**headers, "Authorization": f"Bearer {token}"}
        try:
            async with (
                asyncio.timeout(self._request_seconds),  # the whole request, however slowly the answer arrives
                self._client.stream("POST", self._url, json=payload, headers=headers) as response,
            ):
                body = bytearray()
                if 200 <= response.status_code < 300:  # the body of a refusal is never read, logged or repeated
                    async for chunk in response.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_ANSWER_BYTES:
                            raise _UnusableAnswer
                return response.status_code, response.headers.get("content-type", "").lower(), bytes(body)
        # `from None` throughout: the library's exception text can name the address, and must not travel with ours.
        except httpx2.ConnectError, httpx2.ConnectTimeout:
            raise _NoAnswer(SERVER_UNREACHABLE, "Azure MCP Server could not be reached") from None
        except httpx2.TimeoutException, TimeoutError:
            raise HostError(SERVER_TIMEOUT, "Azure MCP Server did not answer in time") from None
        except httpx2.HTTPError, httpx2.InvalidURL, OSError:
            raise _NoAnswer(SERVER_UNREACHABLE, "Azure MCP Server could not be reached") from None

    async def list_tools(self) -> list[dict[str, Any]]:
        """`tools/list`, as the server answers it. The contract test compares this with the pinned snapshot; the
        appliance itself never needs it, because the allow-list is fixed."""
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(100):  # a paginator that never ends cannot hang the caller
            try:
                page = await self._request("tools/list", {"cursor": cursor} if cursor else {})
            except _UnusableAnswer:
                raise HostError("tool_error", "tools/list answered an error") from None
            tools += [tool for tool in page.get("tools", []) if isinstance(tool, dict)]
            cursor = page.get("nextCursor")
            if not isinstance(cursor, str) or not cursor:
                break
        return tools

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResult:
        _check_allowed(tool)
        if self._client is None:
            raise HostError("not_open", "the host is not open")
        started = time.monotonic()
        try:
            try:
                result = await self._request("tools/call", {"name": tool, "arguments": dict(arguments)})
                content = result.get("content")
                structured = result.get("structuredContent")
                text = "".join(
                    item["text"]
                    for item in (content if isinstance(content, list) else [])
                    if isinstance(item, dict) and isinstance(item.get("text"), str)
                )
                is_error = result.get("isError") is True
                if structured is None and not text and not is_error:
                    # An answer that says nothing is not an observation, so it is not stored as one.
                    raise _UnusableAnswer
            except HostError:
                raise
            except Exception:  # noqa: BLE001 - the boundary: whatever a server's answer breaks, the code is fixed
                # `_UnusableAnswer`, and anything unforeseen in reading what a server sent. Cancellation and a
                # keyboard interrupt are not `Exception`, so they pass through untouched.
                raise HostError("tool_error", f"{tool} answered an error") from None
        except HostError as exc:
            self._log(tool=tool, status=exc.code, started=started)
            raise
        self._log(tool=tool, status="tool_error" if is_error else "ok", started=started)
        return ToolResult(
            tool=tool,
            arguments=dict(arguments),
            structured=structured,
            text=text,
            server_name=self._server_name,
            server_version=self._server_version,
            protocol_version=self._protocol_version,
            is_error=is_error,
        )


@dataclass
class Recording:
    tool: str
    arguments: dict[str, Any]
    structured: Any
    text: str
    server_name: str
    server_version: str
    protocol_version: str

    @classmethod
    def from_file(cls, path: Path) -> Recording:
        data = json.loads(path.read_text(encoding="utf-8"))
        info = data.get("serverInfo") or {}
        return cls(
            tool=data["tool"],
            arguments=dict(data.get("arguments") or {}),
            structured=data.get("structuredContent"),
            text=str(data.get("content", "")),
            server_name=str(info.get("name", "")),
            server_version=str(info.get("version", "")),
            protocol_version=str(data.get("protocolVersion", "")),
        )

    def matches(self, tool: str, arguments: dict[str, Any]) -> bool:
        if self.tool != tool:
            return False
        given = {k: v for k, v in arguments.items() if v is not None}
        if set(given) != set(self.arguments):
            return False
        return all(expected == WILDCARD or given[key] == expected for key, expected in self.arguments.items())


@dataclass
class RecordedAzureMcpHost(AzureMcpHost):
    """Replays recordings (`samples/azure-mcp/*.json`): the same allow-list, the same result shape, no process."""

    recordings: list[Recording] = field(default_factory=list)
    mode: str = "recorded"
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    @classmethod
    def from_directory(cls, directory: Path) -> RecordedAzureMcpHost:
        files = sorted(directory.glob("*.json"))
        if not files:
            raise HostError("no_recordings", "the recordings directory holds no recordings")
        return cls(recordings=[Recording.from_file(p) for p in files])

    async def call(self, tool: str, arguments: dict[str, Any]) -> ToolResult:
        _check_allowed(tool)
        self.calls.append((tool, dict(arguments)))
        for recording in self.recordings:
            if recording.matches(tool, arguments):
                return ToolResult(
                    tool=tool,
                    arguments=dict(arguments),
                    structured=recording.structured,
                    text=recording.text,
                    server_name=recording.server_name,
                    server_version=recording.server_version,
                    protocol_version=recording.protocol_version,
                )
        raise HostError("no_recording", f"no recording matches {tool} with these arguments")


def _observed_payload(result: ToolResult) -> Any:
    """What the tool observed. Azure MCP Server 3.0.0 leaves `structuredContent` empty and answers with one JSON
    text, `{"status", "message", "results", "duration"}` (seen against real Azure on 2026-12-26); `results` holds
    what the recordings carry as structured content. A status outside 2xx is the tool failing, whatever `isError`
    says. Text that is not this wrapper is kept as text."""
    if result.structured is not None:
        return result.structured
    try:
        answer = _loads(result.text)
    except ValueError:
        return {"content": result.text}
    if not isinstance(answer, dict) or type(answer.get("status")) is not int or "message" not in answer:
        return {"content": result.text}
    if not 200 <= answer["status"] < 300:
        raise HostError("tool_error", f"{result.tool} answered an error")
    results = answer.get("results")
    return results if isinstance(results, dict) else {"content": result.text}


def evidence_from_result(
    result: ToolResult,
    *,
    identity_mode: IdentityMode,
    now: datetime,
    collection_run_id: str | None = None,
    max_rows: int = 5_000,
    actor_hash: str | None = None,
    ttl_override: timedelta | None = None,
) -> Evidence:
    """Observed evidence from one result: what the tool observed is hashed, redacted and normalised by the tool."""
    if result.is_error:
        raise HostError("tool_error", f"{result.tool} answered an error")
    subscription = result.arguments.get("subscription")
    subject = Subject(
        scope=ScopeKind.SUBSCRIPTION if subscription else ScopeKind.TENANT,
        subscriptionId=str(subscription).lower() if subscription else None,
    )
    provenance = SourceProvenance(
        sourceType=SourceType.AZURE_MCP,
        tool=result.tool,
        serverName=result.server_name or None,
        serverVersion=result.server_version or None,
        protocolVersion=result.protocol_version or None,
        parametersRedacted={k: sha256_text(json.dumps(v, sort_keys=True)) for k, v in result.arguments.items()},
        identityMode=identity_mode,
        actorId=actor_hash,
    )
    try:
        return ingest(
            kind=EvidenceKind.AZURE_MCP_RESULT,
            evidence_class=EvidenceClass.OBSERVED,
            payload=_observed_payload(result),
            subject=subject,
            provenance=provenance,
            authenticated=True,
            now=now,
            collection_run_id=collection_run_id,
            max_rows=max_rows,
            ttl_override=ttl_override,
        )
    except IngestionError as exc:
        # The engine refused the result (too many rows, a row without its id). The run records the engine's own
        # code for this tool and goes on, exactly as it does when the tool itself fails.
        raise HostError(exc.code, f"{result.tool} gave a result that cannot be stored") from None
    except RecursionError:
        # A result nested so deeply that hashing or redacting it runs out of stack. Nothing was stored.
        raise HostError("tool_error", f"{result.tool} gave a result that cannot be stored") from None
