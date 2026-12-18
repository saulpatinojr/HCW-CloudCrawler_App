"""Fakes for the hosted Azure MCP connection (ADR 0008). Nothing here reaches a network: `handle` is a function an
`httpx2.MockTransport` calls in-process, and `loopback_app` serves the same function on 127.0.0.1 for the tests that
drive the whole appliance. Every token is an obviously made-up string. The fixtures that use these are in
`conftest.py`."""

from __future__ import annotations

import json
import time
from pathlib import Path

RECORDINGS = Path(__file__).resolve().parents[1] / "samples" / "azure-mcp"

FAKE_TOKEN = "fake-token-for-tests-only-1"
FAKE_TOKEN_2 = "fake-token-for-tests-only-2"
FAKE_IDENTITY_HEADER = "fake-identity-header-for-tests-only"
FAKE_AUDIENCE = "api://00000000-0000-0000-0000-0000000000a1"
FAKE_IDENTITY_CLIENT_ID = "00000000-0000-0000-0000-0000000000a2"


class FakeAzureMcp:
    """Azure MCP Server 3.0.0 over HTTP, faked: `initialize`, `tools/list` and `tools/call` answered from the
    recordings in `samples/azure-mcp`, as server-sent events (what the real server sends) or as plain JSON.

    `plan` scripts the next answers, one entry per request, before the normal behaviour resumes: `"refuse"` (the
    connection fails), `"timeout"` (no answer in time), `"drop"` (the connection breaks mid-answer), a status number
    (`401`, `403`, `502`), `"garbage"` (a `200` that is not JSON-RPC), `"rpc-error"` (a JSON-RPC error), or `"ok"`.
    A step may also be a function taking the request and returning the response, for an answer no word describes.
    `accept` is the set of tokens that are let in; `None` lets everyone in (incoming sign-in switched off)."""

    def __init__(self, *, version: str = "3.0.0+fake", sse: bool = True, accept: set[str] | None = None) -> None:
        from cloud_crawler_appliance.mcp_host.host import Recording

        self.version = version
        self.sse = sse
        self.accept = accept
        self.plan: list[object] = []
        self.requests: list[dict] = []
        self.extra_results: dict[str, dict] = {}
        self._recordings = [Recording.from_file(p) for p in sorted(RECORDINGS.glob("*.json"))]

    @property
    def methods(self) -> list[str]:
        return [r["method"] for r in self.requests]

    def handle(self, request):
        import httpx2

        body = json.loads(request.content)
        self.requests.append(
            {
                "method": body.get("method"),
                "params": body.get("params"),
                "headers": {k.lower(): v for k, v in request.headers.items()},
                "url": str(request.url),
                "host": request.url.host,
            }
        )
        step = self.plan.pop(0) if self.plan else "ok"
        if callable(step):
            return step(request)
        if step == "refuse":
            raise httpx2.ConnectError("All connection attempts failed", request=request)
        if step == "timeout":
            raise httpx2.ReadTimeout("", request=request)
        if step == "drop":
            raise httpx2.RemoteProtocolError("Server disconnected without sending a response.", request=request)
        if isinstance(step, int):
            return httpx2.Response(step, headers={"WWW-Authenticate": "Bearer"}, text="refused: do not repeat me")
        if step == "garbage":
            return httpx2.Response(200, headers={"content-type": "text/html"}, text="<html>not the server</html>")
        if self.accept is not None:
            sent = request.headers.get("authorization", "")
            if not sent.startswith("Bearer ") or sent[7:] not in self.accept:
                return httpx2.Response(401, headers={"WWW-Authenticate": "Bearer"})
        if step == "rpc-error":
            return self._answer(body["id"], error={"code": -32602, "message": "invalid params"})
        return self._answer(body["id"], result=self._result(body))

    def _result(self, body: dict) -> dict:
        method = body.get("method")
        if method == "initialize":
            return {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "Azure MCP Server", "version": self.version},
            }
        if method == "tools/list":
            return {"tools": [{"name": "group_list", "inputSchema": {"type": "object"}}]}
        name, arguments = body["params"]["name"], body["params"]["arguments"]
        if name in self.extra_results:
            return self.extra_results[name]
        for recording in self._recordings:
            if recording.matches(name, arguments):
                return {
                    "content": [{"type": "text", "text": recording.text}],
                    "structuredContent": recording.structured,
                    "isError": False,
                }
        return {"content": [{"type": "text", "text": "no such data"}], "isError": True}

    def _answer(self, request_id, **fields):
        import httpx2

        message = json.dumps({"jsonrpc": "2.0", "id": request_id, **fields})
        if self.sse:
            return httpx2.Response(
                200, headers={"content-type": "text/event-stream"}, text=f"event: message\ndata: {message}\n\n"
            )
        return httpx2.Response(200, headers={"content-type": "application/json"}, text=message)


class FakeIdentityEndpoint:
    """The container's managed identity endpoint, faked (Microsoft Learn, "Managed identities in Azure Container
    Apps"): a `GET` with `X-IDENTITY-HEADER` answers `access_token` and `expires_on`. `tokens` are handed out in
    order (the last one repeats); `plan` scripts failures: a status number, `"refuse"`, `"garbage"`, or a function
    taking the request and returning the response."""

    def __init__(self, tokens: tuple[str, ...] = (FAKE_TOKEN, FAKE_TOKEN_2), *, lifetime: int = 3600) -> None:
        self.tokens = list(tokens)
        self.lifetime = lifetime
        self.plan: list[object] = []
        self.requests: list[dict] = []
        self.expires_on: str | None = None  # set to send a fixed value instead of now + lifetime

    def handle(self, request):
        import httpx2

        self.requests.append(
            {
                "method": request.method,
                "url": str(request.url),
                "path": request.url.path,
                "params": dict(request.url.params.multi_items()),
                "headers": {k.lower(): v for k, v in request.headers.items()},
                "host": request.url.host,
            }
        )
        step = self.plan.pop(0) if self.plan else "ok"
        if callable(step):
            return step(request)
        if step == "refuse":
            raise httpx2.ConnectError("All connection attempts failed", request=request)
        if isinstance(step, int):
            return httpx2.Response(step, json={"error": "invalid_request", "error_description": "do not repeat me"})
        if step == "garbage":
            return httpx2.Response(200, text="not json")
        if request.headers.get("x-identity-header") != FAKE_IDENTITY_HEADER:
            return httpx2.Response(403, text="wrong identity header")
        token = self.tokens.pop(0) if len(self.tokens) > 1 else self.tokens[0]
        expires_on = self.expires_on if self.expires_on is not None else str(int(time.time()) + self.lifetime)
        return httpx2.Response(
            200,
            json={
                "access_token": token,
                "expires_on": expires_on,
                "resource": request.url.params.get("resource"),
                "token_type": "Bearer",
                "client_id": request.url.params.get("client_id"),
            },
        )


def loopback_app(azmcp: FakeAzureMcp, identity: FakeIdentityEndpoint):
    """One small web application for 127.0.0.1: `POST /` is the fake Azure MCP Server, `GET /msi/token` the fake
    identity endpoint. The scripted `"refuse"`, `"timeout"` and `"drop"` steps are for the in-process transport only."""
    import httpx2
    from starlette.applications import Starlette
    from starlette.responses import Response
    from starlette.routing import Route

    async def relay(request, handle) -> Response:
        mirrored = httpx2.Request(
            request.method, str(request.url), headers=dict(request.headers), content=await request.body()
        )
        answer = handle(mirrored)
        headers = {k: v for k, v in answer.headers.items() if k.lower() in {"content-type", "www-authenticate"}}
        return Response(content=answer.content, status_code=answer.status_code, headers=headers)

    async def mcp(request) -> Response:
        return await relay(request, azmcp.handle)

    async def token(request) -> Response:
        return await relay(request, identity.handle)

    return Starlette(routes=[Route("/", mcp, methods=["POST"]), Route("/msi/token", token, methods=["GET"])])
