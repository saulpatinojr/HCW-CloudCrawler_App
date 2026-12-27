"""The web page (ADR 0010): a few static files at `/` and `/web/`, and one small route behind the sign-in.

The files hold no data, so they are served without a token; a browser has to load them before it can sign in. Everything
the page shows comes from the same `/mcp` tools every other client uses, with the person's own token, so the page adds
no second way in. The token stays in the page's memory: it is never stored by the browser and never kept here."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from cloud_crawler_appliance import __version__
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.security.entra import ENTRA_AUTHORITY

FILES = Path(__file__).parent / "files"
_TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".woff2": "font/woff2",
}
ASSETS = {
    "/": "index.html",
    "/web/app.css": "app.css",
    "/web/app.js": "app.js",
    "/web/auth.js": "auth.js",
    "/web/editor.js": "editor.js",
    "/web/figtree-OFL.txt": "figtree-OFL.txt",
    "/web/figtree.woff2": "figtree.woff2",
    "/web/logic.js": "logic.js",
    "/web/logo.svg": "logo.svg",
    "/web/rules.js": "rules.js",
    "/web/theme.css": "theme.css",
    "/web/ui.js": "ui.js",
}
CONFIG_PATH = "/web/config.json"
# Exact paths, never a prefix: what is not in this list needs a token.
PUBLIC_PATHS = frozenset((*ASSETS, CONFIG_PATH))
_LOOPBACK = ("127.0.0.1", "localhost", "[::1]")


def web_origins(settings: Settings) -> list[str]:
    """The `Origin` values the MCP endpoint accepts from a browser: this appliance's own names, when it has the page."""
    if not settings.web_page:
        return []
    return [f"{'http' if host.startswith(_LOOPBACK) else 'https'}://{host}" for host in settings.allowed_hosts]


def _headers(settings: Settings) -> dict[str, str]:
    connect = "'self'" + (f" {ENTRA_AUTHORITY}" if settings.auth_mode == "entra" else "")
    policy = (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; "
        f"connect-src {connect}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return {
        "Content-Security-Policy": policy,
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cache-Control": "no-cache",
        "X-Frame-Options": "DENY",
    }


def add_web_page(app: FastAPI, settings: Settings, *, can_read: bool, kept: str, timed: dict[str, Any]) -> None:
    """`can_read`: whether there is an Azure MCP host, so whether "Read Azure now" can work. `kept`: where the records
    are, in the word /api/health uses. `timed`: when the last timed read ended and whether it got everything, as
    schedule.py updates it; empty before the first."""
    headers = _headers(settings)

    def serve(name: str):
        body = (FILES / name).read_bytes()
        media_type = _TYPES[Path(name).suffix]

        def file() -> Response:
            return Response(body, media_type=media_type, headers=headers)

        return file

    for path, name in ASSETS.items():
        app.add_api_route(path, serve(name), methods=["GET", "HEAD"])

    # Identifiers a sign-in address shows anyway; nothing about what the appliance has read.
    sign_in = (
        {
            "authority": f"{ENTRA_AUTHORITY}/{settings.entra_tenant_id}",
            "clientId": settings.web_client_id,
            "scope": settings.web_scope,
        }
        if settings.auth_mode == "entra"
        else None
    )

    @app.api_route(CONFIG_PATH, methods=["GET", "HEAD"])
    def config() -> JSONResponse:
        return JSONResponse({"signIn": sign_in}, headers=headers)

    @app.get("/api/page")
    def page(request: Request):
        # The rule /mcp has: without it, a site that points its own name at this computer could read the answer.
        host = request.headers.get("host", "").lower()
        own = settings.allowed_hosts or _LOOPBACK
        if host not in own and (settings.allowed_hosts or host.rpartition(":")[0] not in own):
            return JSONResponse({"error": {"code": "invalid_host", "message": "Invalid Host header"}}, status_code=421)
        return {
            "subscriptions": list(settings.web_subscription_ids),
            "canRead": can_read,
            "readEveryHours": settings.read_every_hours,
            "lastTimedRead": timed or None,
            "kept": kept,
            "evidenceTtlHours": settings.evidence_ttl_hours,
            "version": __version__,
        }
