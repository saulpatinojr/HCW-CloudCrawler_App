"""The appliance's own managed identity, asked for a token for one audience at a time: the Azure MCP application
(ADR 0008, decision 2.4) or, when the records are kept in Azure Storage, that (records.py).

Inside an Azure container app, the platform hands the container two variables: `IDENTITY_ENDPOINT` (a local address)
and `IDENTITY_HEADER` (a value the platform rotates, sent back as a header so that only code inside the container can
ask). A token is one plain HTTP `GET` to that address (Microsoft Learn, "Managed identities in Azure Container Apps",
REST endpoint reference: https://learn.microsoft.com/azure/container-apps/managed-identity). No Azure SDK is used or
installed.

No token is ever asked for Azure Resource Manager. A token is kept in memory until shortly before it expires and is
never written to a log, a file, the ledger, an error message or a response. Neither is the value of `IDENTITY_HEADER`.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

import httpx2

from cloud_crawler_appliance.mcp_host.errors import HostError

IDENTITY_ENDPOINT_KEY = "IDENTITY_ENDPOINT"
IDENTITY_HEADER_KEY = "IDENTITY_HEADER"
IDENTITY_HEADER_NAME = "X-IDENTITY-HEADER"
IDENTITY_API_VERSION = "2019-08-01"
# The endpoint is local to the container, so it answers quickly or not at all.
IDENTITY_CONNECT_TIMEOUT_SECONDS = 5
IDENTITY_READ_TIMEOUT_SECONDS = 10
# The whole request, however slowly the answer arrives.
IDENTITY_TOTAL_TIMEOUT_SECONDS = 20
# A token is dropped this long before it expires, so one is never sent that runs out during a call. A call may take
# up to CC_AZMCP_CONNECT_TIMEOUT_SECONDS plus CC_AZMCP_READ_TIMEOUT_SECONDS (30 and 230 at most), and a test holds
# this number above that sum.
REFRESH_MARGIN_SECONDS = 300
MAX_TOKEN_CHARS = 16_384
MAX_RESPONSE_BYTES = 65_536

_UNAVAILABLE = "the managed identity endpoint gave no token"


def _unavailable() -> HostError:
    # One fixed sentence for every cause: the endpoint's answer may quote the request, so none of it is repeated.
    return HostError("identity_unavailable", _UNAVAILABLE)


class ManagedIdentityTokens:
    """`await tokens.get()` answers a token for `audience`, asking the identity endpoint only when none is held or
    the held one is close to expiry; `get(fresh=True)` always asks. Every failure is `identity_unavailable`."""

    def __init__(
        self,
        *,
        audience: str,
        client_id: str,
        env: Mapping[str, str] | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._audience = audience
        self._client_id = client_id
        self._env = env
        self._transport = transport  # tests hand in a fake endpoint; nothing else uses it
        self._clock = clock
        self._token = ""
        self._expires_at = 0.0
        self.requests = 0  # how many times the endpoint was asked (a count, safe to log)

    def __repr__(self) -> str:  # never the token, the audience or the client id
        return "ManagedIdentityTokens()"

    async def get(self, *, fresh: bool = False) -> str:
        if not fresh and self._token and self._clock() < self._expires_at - REFRESH_MARGIN_SECONDS:
            return self._token
        self._token, self._expires_at = "", 0.0
        token, expires_at = await self._request()
        self._token, self._expires_at = token, expires_at
        return token

    async def _request(self) -> tuple[str, float]:
        env = os.environ if self._env is None else self._env
        endpoint = env.get(IDENTITY_ENDPOINT_KEY, "").strip()
        header = env.get(IDENTITY_HEADER_KEY, "")
        if not endpoint or not header.strip() or not _usable_endpoint(endpoint):
            raise _unavailable()
        self.requests += 1
        timeout = httpx2.Timeout(IDENTITY_READ_TIMEOUT_SECONDS, connect=IDENTITY_CONNECT_TIMEOUT_SECONDS)
        try:
            # trust_env=False: the request never goes through a proxy named in the environment, which would be
            # handed the identity header. Redirects are not followed, for the same reason.
            async with (
                httpx2.AsyncClient(
                    transport=self._transport, timeout=timeout, trust_env=False, follow_redirects=False
                ) as client,
                asyncio.timeout(IDENTITY_TOTAL_TIMEOUT_SECONDS),
                client.stream(
                    "GET",
                    endpoint,
                    params={
                        "resource": self._audience,
                        "api-version": IDENTITY_API_VERSION,
                        "client_id": self._client_id,
                    },
                    headers={IDENTITY_HEADER_NAME: header, "Accept": "application/json"},
                ) as response,
            ):
                if response.status_code != 200:  # the body of a refusal is never read
                    raise _unavailable()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw += chunk
                    if len(raw) > MAX_RESPONSE_BYTES:  # the limit is applied while reading, not afterwards
                        raise _unavailable()
        except HostError:
            raise
        except httpx2.HTTPError, httpx2.InvalidURL, ValueError, OSError:  # OSError includes TimeoutError
            raise _unavailable() from None
        try:
            body = json.loads(raw)
        except ValueError, RecursionError:
            raise _unavailable() from None
        token = body.get("access_token") if isinstance(body, dict) else None
        if not isinstance(token, str) or not _usable_token(token):
            raise _unavailable()
        return token, _expiry(body.get("expires_on"))


def _usable_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname) and "@" not in parts.netloc


def _usable_token(token: str) -> bool:
    # Printable, no spaces: the value goes into an HTTP header, so a line break or a space is never accepted.
    return 0 < len(token) <= MAX_TOKEN_CHARS and all(33 <= ord(c) <= 126 for c in token)


def _expiry(value: object) -> float:
    """`expires_on` is the expiry as seconds since 1970, sent as text. Anything else means "not known", which is
    treated as already expired: the token is used for the request at hand and asked for again next time."""
    try:
        return float(int(str(value)))
    except ValueError, OverflowError:  # OverflowError: hundreds of digits, too large for a float
        return 0.0
