"""The application factory: a flat /api/health, the MCP endpoint at /mcp (streamable HTTP, stateless), the error
envelope for every other /api path, and no-store on everything under /api. With `CC_AUTH_MODE=entra` every route
except /api/health needs a valid Microsoft Entra access token (ADR 0004); so do the data and the tools behind the web
page, whose own files are open (ADR 0010)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cloud_crawler_core import __version__ as engine_version
from cloud_crawler_core.detectors import DETECTORS
from cloud_crawler_core.ledger import InMemoryLedger
from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from cloud_crawler_appliance import ADDON_ID, __version__
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.edition import CAPABILITIES, EDITION, azure_connectivity, refuse_forbidden_env
from cloud_crawler_appliance.mcp_host import (
    AzureMcpHost,
    HttpAzureMcpHost,
    RecordedAzureMcpHost,
    StdioAzureMcpHost,
)
from cloud_crawler_appliance.mcp_server import AuthPolicy, build_mcp_server
from cloud_crawler_appliance.records import Records, RecordsError, Store, store_for
from cloud_crawler_appliance.schedule import read_on_a_timer
from cloud_crawler_appliance.security import logging as logs
from cloud_crawler_appliance.security.entra import EntraAuthMiddleware, JwksFetcher, TokenVerifier
from cloud_crawler_appliance.web import PUBLIC_PATHS, add_web_page, web_origins

MCP_PATH = "/mcp"
MCP_PROTOCOL_VERSION = "2026-07-28"


def _envelope(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def host_for(settings: Settings, env=None) -> AzureMcpHost | None:
    """The Azure MCP host the settings ask for, or None when the appliance has no Azure tool."""
    if settings.azmcp_mode == "stdio":
        return StdioAzureMcpHost(env)
    if settings.azmcp_mode == "recorded":
        return RecordedAzureMcpHost.from_directory(Path(settings.azmcp_recordings))
    if settings.azmcp_mode == "http":
        # Nothing is opened here: the address is called, and a token asked for, only when a run starts.
        return HttpAzureMcpHost.from_settings(settings, env)
    return None


def create_app(
    settings: Settings | None = None,
    *,
    ledger: InMemoryLedger | None = None,
    env=None,
    host: AzureMcpHost | None = None,
    jwks_fetcher: JwksFetcher | None = None,
    store: Store | None = None,
) -> FastAPI:
    """`jwks_fetcher` replaces the HTTPS key-set download and `store` the place the records are kept in (tests hand in
    local ones; nothing else uses them)."""
    settings = settings or Settings.from_env(env)
    refuse_forbidden_env(env)
    logs.configure(silent=settings.log_silent)
    ledger = ledger if ledger is not None else InMemoryLedger()
    host = host if host is not None else host_for(settings, env)
    records = Records(ledger, store or store_for(settings, env))
    reading = asyncio.Lock()
    last_timed_read: dict[str, Any] = {}
    entra = settings.auth_mode == "entra"
    verifier = TokenVerifier(settings, jwks_fetcher) if entra else None
    mcp = build_mcp_server(
        ledger,
        max_rows=settings.max_rows,
        host=host,
        observed_ttl=timedelta(hours=settings.evidence_ttl_hours),
        partly_read=settings.partly_read_subscription_ids,
        auth=AuthPolicy(required=entra, human_scope=settings.entra_human_scope),
        records=records,
        reading=reading,
    )
    transport_security = (
        TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(settings.allowed_hosts),
            allowed_origins=web_origins(settings),
        )
        if settings.allowed_hosts
        else None  # the SDK's default: loopback hosts only
    )
    mcp_app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        max_request_body_size=settings.max_upload_bytes,
        transport_security=transport_security,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logs.log_event("startup", detectors=len(DETECTORS), azmcp=logs.word(settings.azmcp_mode), auth=entra)
        try:
            await records.load()
        except RecordsError as exc:
            logs.log_event("startup_refused", status=logs.word(exc.code), error=True)
            raise
        running = [asyncio.create_task(records.keep_trying())]
        async with mcp_app.router.lifespan_context(mcp_app):
            if settings.read_every_hours and host is not None:
                running.append(
                    asyncio.create_task(read_on_a_timer(settings, ledger, host, records, reading, last_timed_read))
                )
            yield
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await records.save()  # what an earlier save could not keep, or a read that was cut short
        logs.log_event("shutdown")

    app = FastAPI(
        title="Cloud Crawler", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.ledger = ledger
    if verifier is not None:
        # Added before the headers middleware below, so that one stays outermost and its headers reach a 401 too.
        app.add_middleware(
            EntraAuthMiddleware, verifier=verifier, public_paths=PUBLIC_PATHS if settings.web_page else ()
        )

    @app.get("/api/health")
    def health() -> dict:
        return {
            "ok": True,
            "id": ADDON_ID,
            "version": __version__,
            "edition": EDITION,
            "capabilities": list(CAPABILITIES),
            "asOf": _now_iso(),
            "azureConnectivity": azure_connectivity(host.mode, host.auth) if host else azure_connectivity("off"),
            "engine": {"name": "cloud-crawler-core", "version": engine_version, "detectors": sorted(DETECTORS)},
            "auth": settings.auth_mode,
            "mcp": {"path": MCP_PATH, "protocolVersion": MCP_PROTOCOL_VERSION, "stateless": True},
            "ledger": {
                "decisions": len(ledger.decisions),
                "evidence": len(ledger.evidence),
                "openContradictions": len(ledger.open_contradictions()),
                "openProposals": len(ledger.open_proposals()),
                "kept": records.kept,
                "saveFailed": records.save_failed,
                "changesOverruled": records.overruled,
            },
            "limits": {
                "maxUploadBytes": settings.max_upload_bytes,
                "maxRows": settings.max_rows,
                "evidenceTtlHours": settings.evidence_ttl_hours,
            },
            "production": False,
        }

    if settings.web_page:
        add_web_page(app, settings, can_read=host is not None, kept=records.kept, timed=last_timed_read)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    def api_catch_all(rest: str) -> JSONResponse:
        if rest == "health":
            return _envelope(405, "method_not_allowed", "GET only")
        return _envelope(404, "not_found", "no such route")

    @app.exception_handler(HTTPException)
    async def http_exception(_: Request, exc: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error")
        return _envelope(exc.status_code, code, str(exc.detail) if exc.status_code < 500 else "error")

    @app.exception_handler(RequestValidationError)
    async def validation_exception(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _envelope(422, "invalid_request", "request did not validate")

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logs.log_exception("unhandled_error", exc)
        return _envelope(500, "internal_error", "internal error")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    app.mount("/", mcp_app)
    return app
