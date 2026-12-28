"""The web page (ADR 0010): which paths are open, what they send, and that everything behind them needs a sign-in."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from cloud_crawler_appliance import __version__
from cloud_crawler_appliance.api import create_app
from cloud_crawler_appliance.config import Settings
from cloud_crawler_appliance.web import ASSETS, FILES, PUBLIC_PATHS

TENANT = "00000000-0000-0000-0000-000000000002"
API = "00000000-0000-0000-0000-000000000003"
CLIENT = "00000000-0000-0000-0000-000000000006"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
HOST = "hcw-sample-app.example.test"
ENTRA = {
    "CC_AUTH_MODE": "entra",
    "CC_ENTRA_TENANT_ID": TENANT,
    "CC_ENTRA_AUDIENCE": f"api://{API} {API}",
    "CC_ALLOWED_HOSTS": HOST,
    "CC_LOG_SILENT": "1",
}
PAGE = {**ENTRA, "CC_WEB_CLIENT_ID": CLIENT, "CC_WEB_SUBSCRIPTION_IDS": SUBSCRIPTION}


@pytest.fixture
def signed_in_only():
    with TestClient(create_app(env=PAGE), base_url=f"https://{HOST}") as client:
        yield client


def test_the_page_loads_without_a_token_and_nothing_else_does(signed_in_only):
    for path in PUBLIC_PATHS:
        assert signed_in_only.get(path).status_code == 200, path
        assert signed_in_only.post(path).status_code == 401, path
    for path in (
        "/api/page",
        "/mcp",
        "/web/",
        "/web",
        "/web/files/app.js",
        "/web/../api/page",
        "/web/app.js/",
        "/index.html",
    ):
        assert signed_in_only.get(path).status_code == 401, path
    assert signed_in_only.post("/mcp", json={}).status_code == 401


def test_the_open_files_say_nothing_about_what_is_read(signed_in_only):
    config = signed_in_only.get("/web/config.json").json()
    assert config == {
        "signIn": {
            "authority": f"https://login.microsoftonline.com/{TENANT}",
            "clientId": CLIENT,
            "scope": f"api://{API}/access_as_user",
        }
    }
    for path in PUBLIC_PATHS:
        assert SUBSCRIPTION not in signed_in_only.get(path).text


def test_the_browser_is_told_to_run_and_reach_only_what_the_page_needs(signed_in_only):
    for path in PUBLIC_PATHS:
        answer = signed_in_only.get(path)
        policy = dict(part.strip().split(" ", 1) for part in answer.headers["content-security-policy"].split(";"))
        assert policy == {
            "default-src": "'none'",
            "script-src": "'self'",
            "style-src": "'self'",
            "font-src": "'self'",
            "img-src": "'self'",
            "connect-src": "'self' https://login.microsoftonline.com",
            "base-uri": "'none'",
            "form-action": "'none'",
            "frame-ancestors": "'none'",
        }
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert answer.headers["referrer-policy"] == "no-referrer"


def test_the_files_need_nothing_the_policy_refuses():
    html = (FILES / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"\sstyle=|\son\w+=|<style|<script(?![^>]*src=)", html)
    assert set(re.findall(r'(?:src|href)="(/[^"]*)"', html)) <= set(ASSETS)
    script = "".join((FILES / name).read_text(encoding="utf-8") for name in ASSETS.values() if name.endswith(".js"))
    # Text from Azure and from people is never read as markup, and the token is never handed to the browser's storage.
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\b|new Function", script)
    assert "localStorage" not in script and "document.cookie" not in script
    assert set(re.findall(r"sessionStorage\.setItem\((\w+)", script)) == {"PENDING", "KNOWN"}
    assert {p.name for p in FILES.iterdir()} == set(ASSETS.values())


def test_without_a_client_there_is_no_page():
    with TestClient(create_app(env=ENTRA), base_url=f"https://{HOST}") as client:
        assert {client.get(path).status_code for path in PUBLIC_PATHS} == {401}


def test_on_this_computer_the_page_works_without_a_sign_in():
    env = {"CC_LOG_SILENT": "1", "CC_AZMCP_MODE": "recorded", "CC_WEB_SUBSCRIPTION_IDS": f"{SUBSCRIPTION.upper()},"}
    with TestClient(create_app(env=env), base_url="http://127.0.0.1:8080") as client:
        answer = client.get("/")
        assert answer.status_code == 200 and "microsoftonline" not in answer.headers["content-security-policy"]
        assert client.get("/web/config.json").json() == {"signIn": None}
        assert client.get("/api/page").json() == {
            "subscriptions": [SUBSCRIPTION],
            "canRead": True,
            "readEveryHours": 0,
            "lastTimedRead": None,
            "kept": "memory",
            "evidenceTtlHours": 24,
            "version": __version__,
        }
        assert client.get("/api/page").headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("env", "host", "status"),
    [
        ({}, "localhost:8080", 200),
        ({}, "[::1]:8080", 200),
        ({}, "127.0.0.1", 200),
        ({}, "elsewhere.example.test:8080", 421),
        ({"CC_ALLOWED_HOSTS": HOST}, HOST, 200),
        ({"CC_ALLOWED_HOSTS": HOST}, "127.0.0.1:8080", 421),
    ],
)
def test_the_pages_own_route_answers_to_the_appliances_names_only(env, host, status):
    with TestClient(create_app(env={"CC_LOG_SILENT": "1", **env}), base_url=f"http://{host}") as client:
        assert client.get("/api/page").status_code == status


@pytest.mark.parametrize(
    ("env", "host", "origin", "status"),
    [
        ({"CC_ALLOWED_HOSTS": HOST}, HOST, f"https://{HOST}", 200),
        ({"CC_ALLOWED_HOSTS": HOST}, HOST, "https://elsewhere.example.test", 403),
        ({"CC_ALLOWED_HOSTS": HOST}, HOST, f"http://{HOST}", 403),
        ({"CC_ALLOWED_HOSTS": "127.0.0.1:8080"}, "127.0.0.1:8080", "http://127.0.0.1:8080", 200),
        ({}, "127.0.0.1:8080", "http://127.0.0.1:8080", 200),
        ({}, "127.0.0.1:8080", "https://elsewhere.example.test", 403),
    ],
)
def test_the_tools_answer_a_browser_on_the_appliances_own_page_only(env, host, origin, status):
    """A browser names the page it is on in `Origin`; without this the page's own requests would be refused."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "adr_list", "arguments": {}}}
    headers = {"Origin": origin, "Accept": "application/json, text/event-stream"}
    with TestClient(create_app(env={"CC_LOG_SILENT": "1", **env}), base_url=f"https://{host}") as client:
        answer = client.post("/mcp", json=body, headers=headers)
    assert answer.status_code == status
    if status == 200:
        assert json.loads(answer.text)["result"]["structuredContent"]["total"] == 0


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"CC_WEB_CLIENT_ID": "not-an-id"}, "CC_WEB_CLIENT_ID must be"),
        ({"CC_ENTRA_AUDIENCE": API}, "needs an api:// value"),
        ({"CC_WEB_SUBSCRIPTION_IDS": "sub-one"}, "CC_WEB_SUBSCRIPTION_IDS must hold ids"),
        ({"CC_WEB_SUBSCRIPTION_IDS": " ".join(f"00000000-0000-0000-0000-{n:012d}" for n in range(51))}, "at most 50"),
    ],
)
def test_a_setting_that_cannot_work_is_refused_at_start(change, words):
    with pytest.raises(ValueError, match=words):
        Settings.from_env({**PAGE, **change})


def test_a_client_without_sign_in_is_refused():
    with pytest.raises(ValueError, match="CC_AUTH_MODE is off: CC_WEB_CLIENT_ID"):
        Settings.from_env({"CC_WEB_CLIENT_ID": CLIENT})
