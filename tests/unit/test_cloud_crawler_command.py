"""scripts/cloud_crawler.py: what it sends, what it prints and how it fails. No sign-in, no network: both replaced."""

from __future__ import annotations

import http.server
import importlib.util
import io
import json
import re
import threading
import urllib.error
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "scripts" / "cloud_crawler.py"
spec = importlib.util.spec_from_file_location("cloud_crawler_command", PATH)
command = importlib.util.module_from_spec(spec)
spec.loader.exec_module(command)

SUB = "00000000-0000-0000-0000-000000000001"
VALUES = {
    "appliance_fqdn": "hcw-sample-app.example.test",
    "client_application_client_id": "00000000-0000-0000-0000-000000000004",
    "reader_scopes": [f"/subscriptions/{SUB}", f"/subscriptions/{SUB}/resourceGroups/hcw-sample-rg"],
}
ROWS = [
    {"name": "hcw-sample-rg", "location": "samplecentral"},
    {
        "problem": "Use zones",
        "impact": "High",
        "impactedValue": "hcw-sample-plan",
        "retirementDate": "2027-01-02T00:00",
    },
    {"id": "/an/id"},
]


@pytest.fixture
def app(monkeypatch):
    """Answers like the appliance and keeps every request."""
    seen = []
    source = {"tool": "group_list", "status": "ok", "itemCount": 3, "evidenceIds": ["ev_1"]}
    run = {"sources": [source], "summary": {"rows": 3, "errors": 0}}
    tools = {"collection_run_azure": {"run": run}, "evidence_get": {"evidence": {"payload": {"rows": ROWS}}}}

    def urlopen(request, timeout):
        seen.append(request)
        if request.full_url.endswith("/api/health"):
            return io.BytesIO(b'{"version": "0.0.0"}')
        sent = json.loads(request.data)
        if sent["method"] == "tools/list":
            result = {"tools": [{"name": "adr_list", "title": "List decisions"}]}
        elif sent["params"]["name"] in tools:
            result = {"structuredContent": tools[sent["params"]["name"]]}
        else:
            result = {"isError": True, "content": [{"text": "not_found: no such tool"}]}
        return io.BytesIO(json.dumps({"result": result}).encode())

    monkeypatch.setattr(command, "deployment", lambda: VALUES)
    monkeypatch.setattr(command, "token", lambda values: "stand-in")
    monkeypatch.setattr(command.OPENER, "open", urlopen)
    return seen


def test_read_reads_each_subscription_once_and_prints_plain_lines(app, capsys):
    command.main(["read"])
    out = capsys.readouterr().out
    assert "Resource groups: 3 (ok)" in out and "3 readings, 0 errors" in out
    assert "- hcw-sample-rg  samplecentral" in out and "- /an/id" in out
    assert "- [High] hcw-sample-plan: Use zones (retires 2027-01-02)" in out
    runs = [r for r in app if r.data and b"collection_run_azure" in r.data]
    assert len(runs) == 1 and json.loads(runs[0].data)["params"]["arguments"] == {"subscriptionId": SUB}


def test_advisor_categories_share_a_heading_and_retirements_have_their_own(monkeypatch, capsys):
    asked = {"ev_1": {"category": "x"}, "ev_2": {"category": "x"}, "ev_3": {"category": "x", "sub-category": "x"}}
    row = {"problem": "Use zones", "impact": "High", "impactedValue": "hcw-sample-plan"}

    def call(values, bearer, tool, arguments):
        provenance = {"parametersRedacted": asked[arguments["evidenceId"]]}
        return {"evidence": {"provenance": provenance, "payload": {"rows": [row]}}}

    monkeypatch.setattr(command, "call", call)
    source = {"tool": "advisor_recommendation_list", "status": "ok", "itemCount": 1}
    sources = [{**source, "evidenceIds": [e]} for e in asked]
    failed = {**source, "status": "failed", "itemCount": 0, "evidenceIds": []}
    run = {"sources": [*sources, failed], "summary": {"rows": 3, "errors": 1}}
    for kept, says in (("memory", "until the app restarts"), ("azure-storage", "across a restart")):
        command.show(VALUES, "stand-in", run, kept)
        out = capsys.readouterr().out
        assert "Azure Advisor recommendations: 2 (ok, failed)" in out and "Services that will be retired: 1 (ok)" in out
        assert out.count("Azure Advisor") == 1 and f"Kept {says}." in out


def test_the_token_goes_to_mcp_only_and_always_over_https(app):
    command.main(["tools"])
    assert all(r.full_url.startswith("https://hcw-sample-app.example.test/") for r in app)
    for request in app:
        assert bool(request.get_header("Authorization")) is request.full_url.endswith("/mcp")


def test_header_prints_only_the_header(app, capsys):
    command.main(["header"])
    assert json.loads(capsys.readouterr().out) == {"Authorization": "Bearer stand-in"} and app == []


def test_a_refused_tool_and_a_wrong_command_are_explained(app):
    with pytest.raises(command.Problem, match="not_found"):
        command.main(["call", "nothing"])
    for wrong in ([], ["other"], ["call"]):
        with pytest.raises(command.Problem, match="cloud_crawler.py check"):
            command.main(wrong)


def test_a_redirect_is_not_followed_so_the_token_stays_here():
    arrived = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/elsewhere")
            self.end_headers()

        def do_GET(self):
            arrived.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        request = command.urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/mcp", data=b"{}", headers={"Authorization": "Bearer stand-in"}
        )
        with pytest.raises(command.Problem, match="302"):
            command.ask(request)
        server.shutdown()
    assert arrived == []


def test_a_changed_address_says_what_to_do(monkeypatch):
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b""))

    monkeypatch.setattr(command.OPENER, "open", refuse)
    with pytest.raises(command.Problem, match="appliance_allowed_ip_ranges"):
        command.ask(command.urllib.request.Request("https://hcw-sample-app.example.test/api/health"))


@pytest.mark.parametrize(
    "outputs, says",
    [
        ({}, "No deployment"),
        (
            {"appliance_fqdn": {"value": "a.azurecontainerapps.io"}, "client_application_client_id": {"value": None}},
            "closed",
        ),
        ({"appliance_fqdn": {"value": "a.azurecontainerapps.io.example.test"}}, "not an Azure"),
        ({"appliance_fqdn": {"value": "example.test/a.azurecontainerapps.io"}}, "not an Azure"),
    ],
)
def test_no_deployment_or_a_closed_one_is_said(monkeypatch, outputs, says):
    done = command.subprocess.CompletedProcess([], 0, json.dumps(outputs), "")
    monkeypatch.setattr(command.subprocess, "run", lambda *a, **k: done)
    with pytest.raises(command.Problem, match=says):
        command.deployment()


def test_it_holds_no_secret_and_its_packages_are_pinned_and_locked():
    text = PATH.read_text(encoding="utf-8")
    assert (
        "PublicClientApplication" in text and "client_credential" not in text and "build_encrypted_persistence" in text
    )
    lock = PATH.with_name("cloud_crawler.py.lock").read_text(encoding="utf-8")
    for name, version in re.findall(r'"([a-z-]+)==([0-9.]+)"', text):
        assert f'name = "{name}"\nversion = "{version}"' in lock.replace("\r\n", "\n"), name
