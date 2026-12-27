"""Settings from the environment (prefix CC_). Nothing secret is read here; the edition guard refuses secret-bearing
credential variables before this runs. Every key is listed in .env.example."""

from __future__ import annotations

import ipaddress
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

# Upper bound for every numeric setting, so derived values (minutes * 60, bytes) stay representable.
MAX_SETTING = 1_000_000_000


def _int(env: Mapping[str, str], key: str, default: int, *, minimum: int = 0) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or len(raw) > 10:
        raise ValueError(f"{key} must be an integer between {minimum} and {MAX_SETTING}")
    value = int(raw)
    if value < minimum or value > MAX_SETTING:
        raise ValueError(f"{key} must be between {minimum} and {MAX_SETTING}")
    return value


def _flag(env: Mapping[str, str], key: str, default: bool = False) -> bool:
    raw = env.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _hosts(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """Host header values (host or host:port), space or comma separated. No scheme, no path, no spaces inside."""
    raw = env.get(key, "").replace(",", " ")
    hosts = []
    for item in raw.split():
        if "/" in item or "@" in item:
            raise ValueError(f"{key} entries must be host names (host or host:port)")
        hosts.append(item.strip().lower())
    return tuple(dict.fromkeys(hosts))


AZMCP_MODES = ("off", "stdio", "recorded", "http")
# How the appliance signs in to a hosted Azure MCP Server (`http` mode only, ADR 0008). `managed-identity`: a token
# for the Azure MCP application, asked from the container's own identity endpoint. `none`: no token, accepted only
# when the address is this computer's own (a local test server).
AZMCP_AUTH_MODES = ("managed-identity", "none")
AZMCP_LOCAL_HOSTS = ("127.0.0.1", "localhost")
DEFAULT_AZMCP_CONNECT_TIMEOUT_SECONDS = 5
MIN_AZMCP_CONNECT_TIMEOUT_SECONDS = 1
MAX_AZMCP_CONNECT_TIMEOUT_SECONDS = 30
# 180 is what the stdio host uses; 230 stays under the 240 seconds Container Apps ingress allows one request.
DEFAULT_AZMCP_READ_TIMEOUT_SECONDS = 180
MIN_AZMCP_READ_TIMEOUT_SECONDS = 10
MAX_AZMCP_READ_TIMEOUT_SECONDS = 230
MAX_AZMCP_URL_LENGTH = 2048
# Settings that mean something only with CC_AZMCP_MODE=http. Present with another mode, they are refused at start.
AZMCP_HTTP_KEYS = ("CC_AZMCP_URL", "CC_AZMCP_AUTH", "CC_AZMCP_AUDIENCE", "CC_AZMCP_IDENTITY_CLIENT_ID")


def _mode(env: Mapping[str, str], key: str) -> str:
    raw = env.get(key, "").strip().lower() or "off"
    if raw not in AZMCP_MODES:
        raise ValueError(f"{key} must be one of {', '.join(AZMCP_MODES)}")
    return raw


def azmcp_url_is_local(url: str) -> bool:
    """True when the address is this computer's own (`127.0.0.1` or `localhost`), the only place a test server is."""
    return (urlsplit(url).hostname or "") in AZMCP_LOCAL_HOSTS


def _check_azmcp_url(url: str) -> None:
    """`https://` unless the host is this computer's own; no user name, password, query or fragment. The messages
    never repeat the value: an address is the operator's data, and this text reaches the start-up log."""
    if not url:
        raise ValueError("CC_AZMCP_MODE=http needs CC_AZMCP_URL set to the address of the Azure MCP Server")
    if len(url) > MAX_AZMCP_URL_LENGTH or any(ord(c) < 33 or ord(c) > 126 for c in url) or "\\" in url:
        raise ValueError("CC_AZMCP_URL must be a plain web address without spaces")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        _ = parts.port  # raises ValueError for a port that is not a number in range
    except ValueError:
        raise ValueError("CC_AZMCP_URL is not a valid web address") from None
    if parts.scheme not in {"http", "https"} or not host:
        raise ValueError("CC_AZMCP_URL must start with https:// and name a host")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise ValueError("CC_AZMCP_URL must not carry a user name or a password")
    if parts.query or parts.fragment or "?" in url or "#" in url:
        raise ValueError("CC_AZMCP_URL must not carry a query (?...) or a fragment (#...)")
    if parts.scheme == "http" and host not in AZMCP_LOCAL_HOSTS:
        raise ValueError(
            "CC_AZMCP_URL must start with https://; plain http:// is accepted only for this computer's own address "
            "(127.0.0.1 or localhost), for a local test"
        )


# One blob in Azure Storage, on Microsoft's own storage host: the managed identity's token goes to this address.
_RECORDS_BLOB_URL = re.compile(
    r"https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/[a-z0-9](?:-?[a-z0-9]){2,62}/[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.json"
)
MAX_READ_EVERY_HOURS = 168

AUTH_MODES = ("off", "entra")
DEFAULT_HUMAN_SCOPE = "access_as_user"
DEFAULT_CLOCK_SKEW_SECONDS = 60
MAX_CLOCK_SKEW_SECONDS = 300
DEFAULT_JWKS_CACHE_SECONDS = 900
MIN_JWKS_CACHE_SECONDS = 60
MAX_JWKS_CACHE_SECONDS = 86_400
LOOPBACK_BIND_HOST = "127.0.0.1"
_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SCOPE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
ENTRA_KEYS = (
    "CC_ENTRA_TENANT_ID",
    "CC_ENTRA_AUDIENCE",
    "CC_ENTRA_HUMAN_SCOPE",
    "CC_ENTRA_CLOCK_SKEW_SECONDS",
    "CC_ENTRA_JWKS_CACHE_SECONDS",
    "CC_AUTH_REQUIRED_ROLES",
    "CC_WEB_CLIENT_ID",
)
MAX_WEB_SUBSCRIPTIONS = 50
# The loud opt-out that lets sign-in stay off on a non-loopback address (ADR 0004, amendment 2026-10-26).
ALLOW_UNAUTHENTICATED_KEY = "CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK"
MAX_ROLES = 32


def _auth_mode(env: Mapping[str, str], key: str) -> str:
    raw = env.get(key, "").strip().lower() or "off"
    if raw not in AUTH_MODES:
        raise ValueError(f"{key} must be one of {', '.join(AUTH_MODES)}")
    return raw


def _audiences(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """Accepted `aud` values (an application id URI or a client id), space or comma separated."""
    values = []
    for item in env.get(key, "").replace(",", " ").split():
        if len(item) > 256 or any(ord(c) < 33 or ord(c) > 126 for c in item):
            raise ValueError(f"{key} entries must be printable text without spaces, at most 256 characters")
        values.append(item)
    return tuple(dict.fromkeys(values))


def _roles(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """App role values a token must carry one of, comma or space separated (an Entra role value has no spaces)."""
    values = []
    for item in env.get(key, "").replace(",", " ").split():
        if len(item) > 128 or any(ord(c) < 33 or ord(c) > 126 for c in item):
            raise ValueError(f"{key} entries must be printable text without spaces, at most 128 characters")
        values.append(item)
    roles = tuple(dict.fromkeys(values))
    if len(roles) > MAX_ROLES:
        raise ValueError(f"{key} may list at most {MAX_ROLES} roles")
    return roles


def _guids(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    """Ids, comma or space separated, lower-cased."""
    values = tuple(dict.fromkeys(env.get(key, "").replace(",", " ").lower().split()))
    if not all(_GUID.match(v) for v in values) or len(values) > MAX_WEB_SUBSCRIPTIONS:
        raise ValueError(f"{key} must hold ids (GUIDs), at most {MAX_WEB_SUBSCRIPTIONS}")
    return values


def _bind_host(env: Mapping[str, str], key: str) -> str:
    raw = env.get(key, "").strip()
    if not raw:
        return LOOPBACK_BIND_HOST
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        raise ValueError(f"{key} must be an IP address such as 127.0.0.1 or 0.0.0.0") from None


@dataclass(frozen=True)
class Settings:
    port: int = 8080
    log_silent: bool = False
    max_upload_bytes: int = 5 * 1024 * 1024
    max_rows: int = 5_000
    evidence_ttl_hours: int = 24
    # Host header values the MCP transport accepts (DNS-rebinding protection). Empty keeps the SDK's loopback default;
    # a deployment behind an ingress names its own FQDN here.
    allowed_hosts: tuple[str, ...] = ()
    # The Azure MCP host: off (no Azure tool exists), stdio (the development model: Azure MCP Server 3.0.0 as a child
    # process over stdio, the developer's own credential chain), recorded (replay the JSON recordings in a directory),
    # http (a hosted Azure MCP Server 3.0.0 over streamable HTTP, signed in to with a managed identity; ADR 0008).
    azmcp_mode: str = "off"
    azmcp_recordings: str = "samples/azure-mcp"
    # `http` only (ADR 0008): the hosted Azure MCP Server's address, how the appliance signs in to it, and the two
    # timeouts. None of these is a secret: the audience and the client id are identifiers.
    azmcp_url: str = ""
    # "" means the default for the mode: managed-identity with `http`, nothing otherwise.
    azmcp_auth: str = ""
    # The audience of the token the appliance asks for: `api://` and the Azure MCP application's client id.
    azmcp_audience: str = ""
    # The client id of the appliance's own user-assigned managed identity.
    azmcp_identity_client_id: str = ""
    azmcp_connect_timeout_seconds: int = DEFAULT_AZMCP_CONNECT_TIMEOUT_SECONDS
    azmcp_read_timeout_seconds: int = DEFAULT_AZMCP_READ_TIMEOUT_SECONDS
    # Who may call /api and /mcp. off: nobody is asked (the lab default; /api/health is open in both modes).
    # entra: every route except /api/health needs a valid Microsoft Entra access token for the tenant and audience
    # below, and the human-only tools take the actor from the token (ADR 0004).
    auth_mode: str = "off"
    entra_tenant_id: str = ""
    entra_audience: tuple[str, ...] = ()
    entra_human_scope: str = DEFAULT_HUMAN_SCOPE
    entra_clock_skew_seconds: int = DEFAULT_CLOCK_SKEW_SECONDS
    entra_jwks_cache_seconds: int = DEFAULT_JWKS_CACHE_SECONDS
    # The interface uvicorn binds. Loopback unless the deployment says otherwise (the container image sets 0.0.0.0).
    bind_host: str = LOOPBACK_BIND_HOST
    # Entra only. App role values (the token's `roles` claim) of which a caller needs at least one, or the request is
    # answered 403. Empty (the default) means no role check, the behaviour before this setting existed.
    auth_required_roles: tuple[str, ...] = ()
    # Off only. The appliance refuses to start with sign-in off on a non-loopback address unless this is true.
    allow_unauthenticated_non_loopback: bool = False
    # The web page (ADR 0010). With sign-in on it exists only when this names the public client people sign in with;
    # with sign-in off (this computer only) it is always there. Neither value is a secret.
    web_client_id: str = ""
    # The subscriptions the page reads. Shown only to someone signed in.
    web_subscription_ids: tuple[str, ...] = ()
    partly_read_subscription_ids: tuple[str, ...] = ()  # those the Azure MCP identity may read some groups of only
    # Where the ledger is kept across a restart (records.py): a file on this computer, or one blob in Azure Storage
    # reached with a managed identity. Neither set: memory only.
    records_file: str = ""
    records_blob_url: str = ""
    records_identity_client_id: str = ""
    # Read the subscriptions above on a timer (schedule.py). 0: only when a person asks.
    read_every_hours: int = 0

    @property
    def web_page(self) -> bool:
        return self.auth_mode == "off" or bool(self.web_client_id)

    @property
    def web_scope(self) -> str:
        """The scope the page asks a token for: this API's, on its `api://` audience."""
        audience = next((a for a in self.entra_audience if a.startswith("api://")), "")
        return f"{audience}/{self.entra_human_scope}" if audience else ""

    def _check_azmcp(self) -> None:
        if self.azmcp_mode not in AZMCP_MODES:
            raise ValueError(f"CC_AZMCP_MODE must be one of {', '.join(AZMCP_MODES)}")
        low, high = MIN_AZMCP_CONNECT_TIMEOUT_SECONDS, MAX_AZMCP_CONNECT_TIMEOUT_SECONDS
        if not low <= self.azmcp_connect_timeout_seconds <= high:
            raise ValueError(f"CC_AZMCP_CONNECT_TIMEOUT_SECONDS must be between {low} and {high}")
        low, high = MIN_AZMCP_READ_TIMEOUT_SECONDS, MAX_AZMCP_READ_TIMEOUT_SECONDS
        if not low <= self.azmcp_read_timeout_seconds <= high:
            raise ValueError(f"CC_AZMCP_READ_TIMEOUT_SECONDS must be between {low} and {high}")
        given = {
            "CC_AZMCP_URL": self.azmcp_url,
            "CC_AZMCP_AUTH": self.azmcp_auth,
            "CC_AZMCP_AUDIENCE": self.azmcp_audience,
            "CC_AZMCP_IDENTITY_CLIENT_ID": self.azmcp_identity_client_id,
        }
        if self.azmcp_mode != "http":
            stray = [key for key in AZMCP_HTTP_KEYS if given[key]]
            if stray:
                # A hosted address or identity with another mode would leave the operator believing the appliance
                # is connected to a hosted Azure MCP Server when it is not.
                raise ValueError(
                    "settings for a hosted Azure MCP Server are present but CC_AZMCP_MODE is not http: "
                    + ", ".join(stray)
                )
            return
        _check_azmcp_url(self.azmcp_url)
        if not self.azmcp_auth:
            object.__setattr__(self, "azmcp_auth", "managed-identity")  # frozen: the default is resolved once, here
        if self.azmcp_auth not in AZMCP_AUTH_MODES:
            raise ValueError(f"CC_AZMCP_AUTH must be one of {', '.join(AZMCP_AUTH_MODES)}")
        if self.azmcp_auth == "none":
            if not azmcp_url_is_local(self.azmcp_url):
                raise ValueError(
                    "CC_AZMCP_AUTH=none is only for a test server on this computer's own address (127.0.0.1 or "
                    "localhost); a hosted Azure MCP Server needs CC_AZMCP_AUTH=managed-identity"
                )
            stray = [key for key in ("CC_AZMCP_AUDIENCE", "CC_AZMCP_IDENTITY_CLIENT_ID") if given[key]]
            if stray:
                raise ValueError("CC_AZMCP_AUTH=none asks for no token, so remove: " + ", ".join(stray))
            return
        audience = self.azmcp_audience
        if not audience.startswith("api://") or not _GUID.match(audience.removeprefix("api://")):
            raise ValueError(
                "CC_AZMCP_AUTH=managed-identity needs CC_AZMCP_AUDIENCE set to api:// followed by the client id of "
                "the Azure MCP Server's app registration"
            )
        if not _GUID.match(self.azmcp_identity_client_id):
            raise ValueError(
                "CC_AZMCP_AUTH=managed-identity needs CC_AZMCP_IDENTITY_CLIENT_ID set to the client id of the "
                "appliance's own managed identity"
            )

    def _check_records_and_schedule(self) -> None:
        if self.records_file and self.records_blob_url:
            raise ValueError(
                "CC_RECORDS_FILE and CC_RECORDS_BLOB_URL are both set; the records have one place, pick one"
            )
        if self.records_blob_url and not _RECORDS_BLOB_URL.fullmatch(self.records_blob_url):
            raise ValueError(
                "CC_RECORDS_BLOB_URL must be https://<account>.blob.core.windows.net/<container>/<name>.json, with "
                "nothing after it"
            )
        if bool(self.records_blob_url) != bool(self.records_identity_client_id):
            raise ValueError("CC_RECORDS_BLOB_URL and CC_RECORDS_IDENTITY_CLIENT_ID need each other")
        if self.records_identity_client_id and not _GUID.match(self.records_identity_client_id):
            raise ValueError("CC_RECORDS_IDENTITY_CLIENT_ID must be the client id (a GUID) of a managed identity")
        if not 0 <= self.read_every_hours <= MAX_READ_EVERY_HOURS:
            raise ValueError(f"CC_READ_EVERY_HOURS must be between 0 (off) and {MAX_READ_EVERY_HOURS}")
        if self.read_every_hours and self.azmcp_mode == "off":
            raise ValueError("CC_READ_EVERY_HOURS needs a way to read Azure: set CC_AZMCP_MODE")
        if self.read_every_hours and not self.web_subscription_ids:
            raise ValueError("CC_READ_EVERY_HOURS needs CC_WEB_SUBSCRIPTION_IDS set to the subscriptions to read")

    def __post_init__(self) -> None:
        self._check_azmcp()
        self._check_records_and_schedule()
        if self.auth_mode not in AUTH_MODES:
            raise ValueError(f"CC_AUTH_MODE must be one of {', '.join(AUTH_MODES)}")
        if self.auth_mode == "off":
            if self.auth_required_roles:
                raise ValueError("CC_AUTH_REQUIRED_ROLES needs CC_AUTH_MODE=entra (a role check needs a token)")
            if not self.allow_unauthenticated_non_loopback and not ipaddress.ip_address(self.bind_host).is_loopback:
                raise ValueError(
                    f"CC_AUTH_MODE=off on the non-loopback address {self.bind_host} would answer anyone who can reach "
                    f"the port: set CC_AUTH_MODE=entra, bind {LOOPBACK_BIND_HOST}, or (lab only) set "
                    f"{ALLOW_UNAUTHENTICATED_KEY}=true"
                )
        if self.auth_mode == "entra":
            if not _GUID.match(self.entra_tenant_id):
                raise ValueError("CC_AUTH_MODE=entra needs CC_ENTRA_TENANT_ID set to the tenant (directory) id")
            if not self.entra_audience:
                raise ValueError("CC_AUTH_MODE=entra needs CC_ENTRA_AUDIENCE set to the accepted audience value(s)")
            if not _SCOPE.match(self.entra_human_scope):
                raise ValueError("CC_ENTRA_HUMAN_SCOPE must be a scope name such as access_as_user")
            if not 0 <= self.entra_clock_skew_seconds <= MAX_CLOCK_SKEW_SECONDS:
                raise ValueError(f"CC_ENTRA_CLOCK_SKEW_SECONDS must be between 0 and {MAX_CLOCK_SKEW_SECONDS}")
            if not MIN_JWKS_CACHE_SECONDS <= self.entra_jwks_cache_seconds <= MAX_JWKS_CACHE_SECONDS:
                raise ValueError(
                    f"CC_ENTRA_JWKS_CACHE_SECONDS must be between {MIN_JWKS_CACHE_SECONDS} and {MAX_JWKS_CACHE_SECONDS}"
                )
            if self.allow_unauthenticated_non_loopback:
                raise ValueError(f"{ALLOW_UNAUTHENTICATED_KEY} is only for CC_AUTH_MODE=off; remove it")
            if self.web_client_id and not _GUID.match(self.web_client_id):
                raise ValueError("CC_WEB_CLIENT_ID must be the client id (a GUID) of the app people sign in with")
            if self.web_client_id and not self.web_scope:
                raise ValueError("CC_WEB_CLIENT_ID needs an api:// value in CC_ENTRA_AUDIENCE to ask a token for")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        auth_mode = _auth_mode(env, "CC_AUTH_MODE")
        stray = [key for key in ENTRA_KEYS if auth_mode == "off" and env.get(key, "").strip()]
        if stray:
            # Entra settings with authentication off would leave the operator believing the routes are protected.
            raise ValueError("Entra settings are present but CC_AUTH_MODE is off: " + ", ".join(stray))
        allow = _flag(env, ALLOW_UNAUTHENTICATED_KEY)
        return cls(
            port=_int(env, "PORT", 8080, minimum=1),
            log_silent=_flag(env, "CC_LOG_SILENT"),
            max_upload_bytes=_int(env, "CC_MAX_UPLOAD_BYTES", 5 * 1024 * 1024, minimum=1),
            max_rows=_int(env, "CC_MAX_ROWS", 5_000, minimum=1),
            evidence_ttl_hours=_int(env, "CC_EVIDENCE_TTL_HOURS", 24, minimum=1),
            allowed_hosts=_hosts(env, "CC_ALLOWED_HOSTS"),
            azmcp_mode=_mode(env, "CC_AZMCP_MODE"),
            azmcp_recordings=env.get("CC_AZMCP_RECORDINGS", "").strip() or "samples/azure-mcp",
            azmcp_url=env.get("CC_AZMCP_URL", "").strip(),
            azmcp_auth=env.get("CC_AZMCP_AUTH", "").strip().lower(),
            azmcp_audience=env.get("CC_AZMCP_AUDIENCE", "").strip(),
            azmcp_identity_client_id=env.get("CC_AZMCP_IDENTITY_CLIENT_ID", "").strip().lower(),
            azmcp_connect_timeout_seconds=_int(
                env, "CC_AZMCP_CONNECT_TIMEOUT_SECONDS", DEFAULT_AZMCP_CONNECT_TIMEOUT_SECONDS
            ),
            azmcp_read_timeout_seconds=_int(env, "CC_AZMCP_READ_TIMEOUT_SECONDS", DEFAULT_AZMCP_READ_TIMEOUT_SECONDS),
            auth_mode=auth_mode,
            entra_tenant_id=env.get("CC_ENTRA_TENANT_ID", "").strip(),
            entra_audience=_audiences(env, "CC_ENTRA_AUDIENCE"),
            entra_human_scope=env.get("CC_ENTRA_HUMAN_SCOPE", "").strip() or DEFAULT_HUMAN_SCOPE,
            entra_clock_skew_seconds=_int(env, "CC_ENTRA_CLOCK_SKEW_SECONDS", DEFAULT_CLOCK_SKEW_SECONDS, minimum=0),
            entra_jwks_cache_seconds=_int(
                env, "CC_ENTRA_JWKS_CACHE_SECONDS", DEFAULT_JWKS_CACHE_SECONDS, minimum=MIN_JWKS_CACHE_SECONDS
            ),
            bind_host=_bind_host(env, "CC_BIND_HOST"),
            auth_required_roles=_roles(env, "CC_AUTH_REQUIRED_ROLES"),
            allow_unauthenticated_non_loopback=allow,
            web_client_id=env.get("CC_WEB_CLIENT_ID", "").strip().lower(),
            web_subscription_ids=_guids(env, "CC_WEB_SUBSCRIPTION_IDS"),
            partly_read_subscription_ids=_guids(env, "CC_PARTLY_READ_SUBSCRIPTION_IDS"),
            records_file=env.get("CC_RECORDS_FILE", "").strip(),
            records_blob_url=env.get("CC_RECORDS_BLOB_URL", "").strip(),
            records_identity_client_id=env.get("CC_RECORDS_IDENTITY_CLIENT_ID", "").strip().lower(),
            read_every_hours=_int(env, "CC_READ_EVERY_HOURS", 0),
        )
