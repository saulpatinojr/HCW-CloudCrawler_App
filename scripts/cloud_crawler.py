# /// script
# requires-python = ">=3.13"
# dependencies = ["msal==1.40.0", "msal-extensions==1.3.1"]
# ///
"""Use a deployed Cloud Crawler from this computer: signs you in with your browser, asks, and prints the answer.

    uv run scripts/cloud_crawler.py check                  is it running, and does it let me in?
    uv run scripts/cloud_crawler.py read                   read the subscription now and list what it found
    uv run scripts/cloud_crawler.py tools                  everything it can be asked
    uv run scripts/cloud_crawler.py call adr_list '{}'     ask one of those directly
    uv run scripts/cloud_crawler.py header                 the sign-in header, for an MCP client's headers helper

Addresses and ids come from `terraform output` in the deployment folder, so there is nothing to fill in. The sign-in is
kept encrypted for this Windows user (Keychain or the keyring elsewhere) and is never written in plain text."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "infrastructure" / "terraform" / "appliance-azure"
CACHE = Path.home() / ".cloud-crawler" / "sign-in.bin"
TIMEOUT = 120
HOST = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.azurecontainerapps\.(io|us|cn)")


class Problem(Exception):
    """Something the person can act on; printed without a traceback."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The appliance never redirects. urllib would carry the sign-in along to wherever a redirect points."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def deployment() -> dict:
    run = subprocess.run(["terraform", "output", "-json"], cwd=FOLDER, capture_output=True, text=True, encoding="utf-8")
    values = {k: v["value"] for k, v in json.loads(run.stdout or "{}").items()} if run.returncode == 0 else {}
    if not values.get("appliance_fqdn"):
        raise Problem(f"No deployment is recorded in {FOLDER}.")
    if not HOST.fullmatch(values["appliance_fqdn"]):
        raise Problem("The recorded address is not an Azure Container Apps address, so no sign-in is sent to it.")
    if not values.get("client_application_client_id"):
        raise Problem("The deployment is closed to the outside. Set appliance_allowed_ip_ranges and apply it first.")
    return values


def token(values: dict) -> str:
    import msal
    from msal_extensions import PersistedTokenCache, build_encrypted_persistence

    CACHE.parent.mkdir(exist_ok=True)
    app = msal.PublicClientApplication(
        values["client_application_client_id"],
        authority=f"https://login.microsoftonline.com/{values['appliance_settings']['CC_ENTRA_TENANT_ID']}",
        token_cache=PersistedTokenCache(build_encrypted_persistence(str(CACHE))),
    )
    scopes = [f"api://{values['sign_in_application_client_id']}/access_as_user"]
    accounts = app.get_accounts()
    answer = app.acquire_token_silent(scopes, account=accounts[0]) if accounts else None
    if not answer or "access_token" not in answer:
        print("Opening your browser to sign in...", file=sys.stderr)
        answer = app.acquire_token_interactive(scopes, timeout=300)
    if "access_token" not in answer:
        raise Problem(f"Sign-in did not work: {answer.get('error_description') or answer.get('error')}")
    return answer["access_token"]


def ask(request: urllib.request.Request) -> dict:
    try:
        with OPENER.open(request, timeout=TIMEOUT) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        if error.code == 403:
            raise Problem(
                "Refused (403). Most likely your internet address changed: look it up at https://api.ipify.org, put it "
                "in appliance_allowed_ip_ranges, and apply again."
            ) from None
        raise Problem(f"The app answered {error.code}: {error.read(500).decode('utf-8', 'replace')}") from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise Problem(f"The app could not be reached: {error}") from None


def base(values: dict) -> str:
    return f"https://{values['appliance_fqdn']}"


def rpc(values: dict, bearer: str, method: str, params: dict) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    headers = {
        "Authorization": f"Bearer {bearer}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    answer = ask(urllib.request.Request(f"{base(values)}/mcp", data=body, headers=headers))
    if "error" in answer:
        raise Problem(f"The app refused: {answer['error'].get('message')}")
    return answer["result"]


def call(values: dict, bearer: str, tool: str, arguments: dict) -> dict:
    result = rpc(values, bearer, "tools/call", {"name": tool, "arguments": arguments})
    if result.get("isError"):
        raise Problem(" ".join(c.get("text", "") for c in result.get("content", [])))
    return result.get("structuredContent") or {}


HEADINGS = {
    "subscription_list": "Subscriptions it can see",
    "group_list": "Resource groups",
    "group_resource_list": "Resources in those groups",
    "advisor_recommendation_list": "Azure Advisor recommendations",
    "policy_assignment_list": "Policies that apply",
}


def line(row: dict) -> str:
    """One reading in plain words; an unfamiliar one is shown by its name or id."""
    if row.get("problem"):
        retires = f" (retires {row['retirementDate'][:10]})" if row.get("retirementDate") else ""
        return f"[{row.get('impact') or '?'}] {row.get('impactedValue') or '?'}: {row['problem']}{retires}"
    name = row.get("displayName") or row.get("name") or row.get("id") or "(no name)"
    return f"{name}  {row['location']}" if row.get("location") else name


def show(values: dict, bearer: str, run: dict, kept: str) -> None:
    """One list per heading: Advisor is asked once for each of its categories, and once more for what is retiring."""
    lists: dict[str, tuple[list[str], list[str]]] = {}
    for source in run["sources"]:
        heading, rows = HEADINGS.get(source["tool"], source["tool"]), []
        for evidence_id in source["evidenceIds"]:
            evidence = call(values, bearer, "evidence_get", {"evidenceId": evidence_id})["evidence"]
            if "sub-category" in (evidence.get("provenance") or {}).get("parametersRedacted", {}):
                heading = "Services that will be retired"
            rows += [line(row) for row in evidence["payload"].get("rows", [])]
        lines, statuses = lists.setdefault(heading, ([], []))
        lines += rows
        if source["status"] not in statuses:
            statuses.append(source["status"])
    for heading, (lines, statuses) in lists.items():
        print(f"\n{heading}: {len(lines)} ({', '.join(statuses)})")
        for text in lines:
            print(f"  - {text}")
    until = "until the app restarts" if kept == "memory" else "across a restart"
    print(f"\n{run['summary']['rows']} readings, {run['summary']['errors']} errors. Kept {until}.")


def main(args: list[str]) -> None:
    command = args[0] if args else ""
    if command not in ("check", "read", "tools", "call", "header") or (command == "call" and len(args) < 2):
        raise Problem(__doc__)
    values = deployment()
    if command == "header":
        print(json.dumps({"Authorization": f"Bearer {token(values)}"}))
        return
    health = ask(urllib.request.Request(f"{base(values)}/api/health"))
    print(f"Cloud Crawler {health['version']} is running at {base(values)}")
    bearer = token(values)
    if command == "call":
        arguments = json.loads(args[2]) if len(args) > 2 else {}
        print(json.dumps(call(values, bearer, args[1], arguments), indent=2))
        return
    tools = rpc(values, bearer, "tools/list", {})["tools"]
    print(f"You are signed in. {len(tools)} tools are available.")
    if command == "tools":
        for tool in tools:
            print(f"  {tool['name']:<24} {tool.get('title') or tool.get('description', '')[:90]}")
    if command == "read":
        for subscription in sorted({scope.split("/")[2] for scope in values["reader_scopes"]}):
            print(f"\nReading subscription {subscription}...")
            result = call(values, bearer, "collection_run_azure", {"subscriptionId": subscription})
            show(values, bearer, result["run"], health.get("ledger", {}).get("kept", "memory"))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Problem as problem:
        sys.exit(str(problem))
