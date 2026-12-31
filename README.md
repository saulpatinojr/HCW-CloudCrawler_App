<p align="center">
  <img src=".github/assets/banner.svg" width="100%" alt="Cloud Crawler banner in the app's own green: the Hybrid Cloud Works logo and name, the product name and the words 'Architecture decisions, checked against what Azure actually reports', beside a decision with three claims, two that hold and one that does not. It has a light and a dark version.">
</p>

# HCW Cloud Crawler, App edition

[![ci](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/ci.yml/badge.svg)](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/ci.yml)
[![security](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/security.yml/badge.svg)](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/security.yml)
[![CodeQL](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/codeql.yml/badge.svg)](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/codeql.yml)
![Python 3.15](https://img.shields.io/badge/python-3.15-3776AB)
![Azure MCP Server 3.0.0](https://img.shields.io/badge/Azure%20MCP%20Server-3.0.0%20pinned-37652D)
![status: not production](https://img.shields.io/badge/status-not%20production-94A3B8)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

I write architecture decisions for Azure estates, and the hard part was never writing them: it was knowing, six months
later, whether the estate still matched what we decided. So I built Cloud Crawler to keep every decision tied to
evidence, and to say plainly when what Azure reports contradicts what the decision claims.

Cloud Crawler is Hybrid Cloud Works' Azure architecture appliance. **Azure MCP Server 3.0.0 is the source of truth for
what Azure reports; the appliance is the source of truth for what was decided, claimed, contradicted, reviewed and
approved.** Each claim in a decision record is bound to a deterministic detector, so a verdict is always computed from
evidence, never written by a model.

> [!IMPORTANT]
> **Not production.** This is version 0.5.0, the first implementation slice. The image is
> published and one development deployment has run on Azure (2026-12-26), reachable from listed addresses only, and the
> ledger is kept in memory only, unless you say where to keep it (`CC_RECORDS_FILE` or `CC_RECORDS_BLOB_URL`)
> ("What is built today" below and [VALIDATION.md](VALIDATION.md) say exactly what has and has not been exercised).

**Full documentation:** [docs.hybridcloudworks.com/apps/cloud-crawler](https://docs.hybridcloudworks.com/apps/cloud-crawler/)
&nbsp;·&nbsp; **Lab edition on the website:** [docs.hybridcloudworks.com/addons/cloud-crawler](https://docs.hybridcloudworks.com/addons/cloud-crawler/)
&nbsp;·&nbsp; **Decision log:** [ADRs](https://docs.hybridcloudworks.com/apps/cloud-crawler/decision-log/)

## What it keeps

| Record | Meaning |
| --- | --- |
| **Evidence** | What Azure reported (*observed*), what an artifact says (*imported*), what a decision states (*declared*), what was *derived* or *inferred*, and what is *proposed*. Every record is hashed, redacted and carries provenance and an expiry. |
| **Decision record** | An ADR with context, drivers, alternatives, consequences and **claims**, each claim bound to a deterministic detector. |
| **Drift finding** | The verdict of one claim against current evidence: `supported`, `contradicted`, `unknown` or `not-applicable`. **Unknown lowers coverage, never score.** |
| **Contradiction** | An open, dated record that a claim is contradicted by evidence, with the evidence ids. |
| **Review proposal** | What the architects are asked to decide (a `retirement`, `contradiction`, `advisor`, `cost`, `expiry` or `supersession` proposal), with an approval trail. |

## How it works

```mermaid
flowchart LR
    subgraph sources["Evidence in"]
        AZ["Azure MCP Server 3.0.0<br/>read-only tools"]
        ARG["Resource Graph export"]
        TF["Terraform state or plan"]
    end
    subgraph appliance["Cloud Crawler appliance"]
        L[("Evidence ledger<br/>hashed, redacted")]
        D["Decision records<br/>claims bound to detectors"]
        DET{{"Deterministic<br/>detectors"}}
        F["Drift findings<br/>contradictions"]
        R["Review proposals"]
    end
    P(["A person<br/>accepts and decides"])
    AZ -- collection_run_azure --> L
    ARG -- evidence_ingest --> L
    TF -- evidence_ingest --> L
    L --> DET
    D --> DET
    DET --> F --> R
    R -- review_decide --> P
    D -- adr_accept --> P
```

Everything a model or an agent can do goes through the MCP tools below. Accepting a decision and deciding a review are
**human-only** tools: they record only a hash of the person's object id, and with Microsoft Entra sign-in on they need a
token a person signed in to get.

## Why Azure MCP Server, and why pinned at 3.0.0

Azure MCP Server is Microsoft's own MCP server for Azure, so the appliance reads Azure through the same read-only tools
an agent would use, rather than through an SDK of its own. It runs as a **separate process**: the appliance never links
it, never forks it and never stores an Azure credential.

It is pinned to exactly **3.0.0** (npm `@azure/mcp@3.0.0`, and the container image by digest), and a contract test
starts the real server, lists its tools and compares them with a committed snapshot
(`tests/contract/snapshots/azmcp-3.0.0-tools.json`). An upgrade that changes the tool surface fails the build instead
of quietly changing what an observation means. The pin moves only when a decision record says the upgrade criteria are
met ([ADR 0001](https://docs.hybridcloudworks.com/apps/cloud-crawler/decision-log/)).

## Identity: never a secret

| Where it runs | How it reaches Azure MCP Server | Who holds the credential |
| --- | --- | --- |
| A developer's computer | Starts the server as a child process over stdio | The developer's own credential chain (for example `az login`); the appliance never sees a token |
| Hosted (ADR 0008) | Calls a separate server over HTTP with a token from its own **user-assigned managed identity** | Azure; the token is for the Azure MCP application only, kept in memory and never logged or stored |
| A person's own access (on-behalf-of) | Not built | |

The appliance **refuses to start** when `AZURE_CLIENT_SECRET`, `AZURE_CLIENT_CERTIFICATE_PATH`,
`AZURE_CLIENT_CERTIFICATE_PASSWORD`, `AZURE_USERNAME` or `AZURE_PASSWORD` is present, so a secret-bearing setup cannot
start by accident. Optional Microsoft Entra sign-in protects `/api` and `/mcp` ("Signing in with Microsoft Entra" below).

## The hosted run: what is built today

[ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/)
describes the hosted run as **two container apps** in Azure Container Apps, the appliance and Azure MCP Server 3.0.0,
each with its own user-assigned managed identity.

| Piece | State today |
| --- | --- |
| The hosted connection (`CC_AZMCP_MODE=http`) | Built, **off by default**. Tested against a fake server and a fake identity, and against the real 3.0.0 server on `127.0.0.1`. Run once on Azure with a real managed identity (2026-12-26). |
| The image release (`publish-images.yml`) | Built and switched on. `v0.2.1` was the first published image; `v0.4.1` is the newest (2026-12-27). |
| The deployment code (`infrastructure/terraform/appliance-azure/`) | Built: two container apps, two managed identities and the read-only access the connection needs. Applied to one development environment, which ran 0.4.0 and was then removed again with `cleanup.ps1` (both 2026-12-27); CI tests it with mocked providers. |
| The web page (`/`) | Built, and used on the development deployment while it existed (0.3.0, 2026-12-26): the owner signed in with the real Microsoft Entra and said it works. Only Microsoft Edge has been tested. What 0.4.0 added (rules of every kind, uploads, history, reports, settings) was deployed there on 2026-12-27, but has only been used in a browser with made-up data. |
| Keeping the records across a restart (a file, or Azure Storage) and reading Azure on a timer | Built, both off by default. Both were on in the development deployment on 2026-12-27, before it was removed: it read Azure by itself, and what it had read was still there after a restart. A decision surviving a restart there was not tried. |
| On-behalf-of, live collectors beyond the standard sequence, the `cost-ceiling` detector | Not yet. |

## Detectors

Detector ids are only ever added, never renamed.

| Detector | What it checks |
| --- | --- |
| `zone-redundancy` | SQL databases, storage accounts, App Service plans, PostgreSQL flexible servers, Cosmos DB accounts, AKS clusters, scale sets and public IPs. A single VM answers `unknown`: redundancy belongs to the instance set. |
| `public-access-disabled`, `private-endpoint-present` | Twelve data, secret, messaging and compute resource types. |
| `managed-identity` | That a resource uses a managed identity. |
| `tag-required`, `sku-allowed`, `region-allowed`, `type-allowed` | Valued claims, compared with `exists`, `in`, `eq` and the like. |
| `name-pattern` | That names follow a pattern (`*` and `?`, letter case ignored). |
| `https-only`, `tls-minimum`, `customer-managed-key` | Encryption on the way and at rest, for the resource types that carry the setting. |
| `advisor-findings` | A `New` Advisor record is a contradiction; `Dismissed` and `Postponed` are accepted risk. |
| `retirement-exposure` | Opens a retirement proposal with the date and the Advisor remediation. |
| `policy-assignment-present` | That a policy assignment exists at the scope. |

What Azure lists through Azure MCP is a resource's name, type and region, nothing about its settings. So
`region-allowed`, `type-allowed` and `name-pattern` answer from a read of Azure; the rules about settings and tags need
an uploaded inventory (below) and answer `unknown` without one.

Evidence can also come from files: a Resource Graph export (JSON array), or a Terraform state (version 4) or plan
(`terraform show -json`), read through a table of azurerm types; whatever Terraform cannot say stays `unknown`
([ADR 0005](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0005-terraform-evidence-is-read-through-a-provider-type-table/)).

## MCP tools

The MCP endpoint is streamable HTTP, stateless, at `/mcp`. Every tool carries annotations and `meta.callsAzure`.

| Tool | What it does | Caller |
| --- | --- | --- |
| `adr_create` | Create a decision record with its claims, as a draft (or proposed) | model |
| `adr_get` / `adr_list` | Read one decision record / list them | model |
| `adr_accept` | Accept a draft or proposed decision; one it `supersedes` is taken out of use | **human only** |
| `adr_retire` | Take a decision out of use; it is kept but no longer checked | **human only** |
| `detector_list` | List the kinds of rule, with the values each one takes | model |
| `evidence_ingest` | Validate, hash, redact, normalise and store an artifact or an Azure MCP result | model |
| `evidence_list` / `evidence_get` | List evidence without payloads / read one record | model |
| `drift_evaluate` | Run every claim's detector of one decision against the ledger | model |
| `drift_list` | List the findings for one decision, optionally by verdict or only those of the newest check (`latestOnly`), with that check's time and score | model |
| `drift_history` | List the past checks of one decision, with their scores | model |
| `report_bundle` | The last check of one decision as files: `report.md`, `report.json`, `findings.csv`, `NOT-AN-AUDIT.md` | model |
| `contradiction_list` | List open contradictions | model |
| `review_propose` | Open a review proposal | model |
| `review_list` / `review_get` | List review proposals, newest first / read one with its approval trail | model |
| `review_decide` | Approve or reject an open review proposal | **human only** |
| `collection_run_azure` | Run the standard read-only collection through Azure MCP Server. Listed only when a host is configured; the one tool with `meta.callsAzure: true` | **human only** |

## Quick start

You need Python 3.15.2 or later on the 3.15 line and [uv](https://docs.astral.sh/uv/) 0.13.6 or newer (the workflows
use 0.13.8). The contract test also needs Node.js (26 is what CI uses; 22 or later works). With an older uv, install
Python 3.15.2 first, as [CONTRIBUTING.md](CONTRIBUTING.md#set-up-and-check-your-change) describes.

```bash
uv sync --all-packages
uv run ruff check . && uv run ruff format --check .
uv run pytest -q --cov=packages --cov=src
```

Run the appliance on this computer. None of these needs Azure access except the last:

```bash
# no Azure MCP host at all
uv run python -m cloud_crawler_appliance

# the recorded host: collection_run_azure replays the fictional results in samples/azure-mcp
CC_AZMCP_MODE=recorded uv run python -m cloud_crawler_appliance

# the development model: the real Azure MCP Server 3.0.0 over stdio (Node.js, az login first; every call is read-only)
AZURE_TOKEN_CREDENTIALS=AzureCliCredential CC_AZMCP_MODE=stdio uv run python -m cloud_crawler_appliance
```

Then `GET http://127.0.0.1:8080/api/health` answers a flat document with `id`, `version` and `edition` at the top
level, the MCP endpoint is `http://127.0.0.1:8080/mcp`, and the web page is `http://127.0.0.1:8080/`. The same commands are `make run`, `make run-recorded` and
`make run-stdio`.

Run the Azure MCP contract test on its own (it downloads the server from npm; no Azure sign-in, because only
`initialize` and `tools/list` are sent):

```bash
uv run pytest tests/contract -q -m azmcp
```

## The App and its lab edition

The website, hybridcloudworks.com, does not integrate with this repository. It frames the lab edition,
[HCW-CloudCrawler_AddOn](https://github.com/saulpatinojr/HCW-CloudCrawler_AddOn), which installs this repository's
engine (`packages/cloud-crawler-core`) unchanged as a release wheel.

| | App edition (this repository) | Lab edition (the AddOn) |
| --- | --- | --- |
| Reaches Azure | Through Azure MCP Server 3.0.0, read-only | Never: it cannot construct an Azure credential |
| Evidence | Collected from Azure, or ingested from files | Uploaded by a visitor |
| Storage | In memory, or kept in a file or in Azure Storage | In memory, expires after two hours |
| Interface | A web page, an HTTP API and an MCP server | A small pane the website frames |
| Docs | [Apps, Cloud Crawler](https://docs.hybridcloudworks.com/apps/cloud-crawler/) | [Add-ons, Cloud Crawler](https://docs.hybridcloudworks.com/addons/cloud-crawler/) |

The web page is for the people who run this appliance: it reads the subscription, shows what Azure said, turns it into
decisions and asks for a review when one is broken
([ADR 0010](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0010-the-appliance-serves-its-own-web-page/)).
With sign-in off it is always there, on this computer only. With sign-in on it is off until `CC_WEB_CLIENT_ID` names the
app registration people sign in with; `CC_WEB_SUBSCRIPTION_IDS` lists the subscriptions it offers. It has no chat, and
the website does not use it. The approved design is the proposal
[Azure Architecture MCP Appliance on Azure MCP Server 3.0](https://docs.hybridcloudworks.com/architecture/azure-architecture-mcp-appliance/);
its roadmap is section 22.

## Reference

The sections below are the operating reference: settings, sign-in, the real-tenant check and the release steps. The
guides (architecture, configuration, deployment, operations, troubleshooting) are on the
[documentation site](https://docs.hybridcloudworks.com/apps/cloud-crawler/).

## Connecting to a hosted Azure MCP Server

This is the hosted connection of
[ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/): the appliance calls an Azure MCP
Server 3.0.0 that runs somewhere else (in its own container), over HTTP, instead of starting one as a child process.
It is **off by default**, and it changes nothing for the other modes.

**What has and has not been run.** The connection is tested on this computer against a fake server and a fake
identity, and the real Azure MCP Server 3.0.0 answers it over HTTP on this computer's own address (`initialize` and
`tools/list` only). On 2026-12-26 the published image ran in one
development deployment on Azure
([Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/)) and read the subscription
with a real managed identity. The same day it was opened to one listed address and
used by a signed-in person ("Use a deployment from your computer" in
[infrastructure/README.md](infrastructure/README.md)). [VALIDATION.md](VALIDATION.md) has the detail.

**How it signs in, and what it holds.** A managed identity is an identity Azure gives to a running resource, with no
password or key that anyone holds. When a run starts, the appliance asks its own container's identity endpoint (a
local address Azure provides inside the container) for a token whose audience is the Azure MCP Server's app
registration, and sends that token with each request. It does this with one plain HTTP request and no Azure SDK
(Microsoft Learn,
[Managed identities in Azure Container Apps](https://learn.microsoft.com/azure/container-apps/managed-identity)).
That token is for the Azure MCP application only. (When the records are kept in Azure Storage, the appliance asks the
same way for a second one, for storage.) It cannot be used against Azure itself, it is kept in memory until
shortly before it expires, and it is never written to a log, a file, the ledger or a response. The start-up refusals
under "Rules that do not bend" are unchanged: a managed identity needs none of those variables.

### Settings

None of these is a secret. All are refused or checked at start-up, and the message names the setting.

| Setting | Needed | Example | Meaning |
| --- | --- | --- | --- |
| `CC_AZMCP_MODE` | yes | `http` | `off` (default), `recorded`, `stdio` or `http`. |
| `CC_AZMCP_URL` | yes | `https://hcw-sample-azmcp.example.test/` | The Azure MCP Server's address. It must start with `https://`, unless the host is `127.0.0.1` or `localhost` (a test server on this computer). No user name, password, query or fragment. |
| `CC_AZMCP_AUTH` | no | `managed-identity` | `managed-identity` (the default) or `none`. `none` sends no token and is accepted only when the address is `127.0.0.1` or `localhost`. |
| `CC_AZMCP_AUDIENCE` | with `managed-identity` | `api://00000000-0000-0000-0000-000000000004` | The audience of the token: `api://` followed by the client id of the Azure MCP Server's app registration. |
| `CC_AZMCP_IDENTITY_CLIENT_ID` | with `managed-identity` | `00000000-0000-0000-0000-000000000005` | The client id of the appliance's own user-assigned managed identity. |
| `CC_AZMCP_CONNECT_TIMEOUT_SECONDS` | no | `5` | How long to wait for a connection. Default 5, from 1 to 30. |
| `CC_AZMCP_READ_TIMEOUT_SECONDS` | no | `180` | How long one request may take in all, from sending it to the last byte of its answer. Default 180, from 10 to 230 (Azure Container Apps allows one request 240 seconds). |

The appliance refuses to start, with exit code 3 and one line that names the setting, when: the mode is `http` and
the address is missing, is plain `http://` to anything but this computer, or carries a user name, a query or a
fragment; `CC_AZMCP_AUTH=none` is used with an address that is not this computer's own; the audience or the client
id is missing or is not the expected shape; a timeout is out of range; or any of `CC_AZMCP_URL`, `CC_AZMCP_AUTH`,
`CC_AZMCP_AUDIENCE` and `CC_AZMCP_IDENTITY_CLIENT_ID` is set while the mode is not `http` (so a half-finished setup
cannot look connected). Azure itself provides `IDENTITY_ENDPOINT` and `IDENTITY_HEADER` inside a container app that
has a managed identity; you never set those by hand.

### What you see

`GET /api/health` reports `"azureConnectivity": "http-managed-identity"`. That line says what is configured. It is
not a live check, and the health route calls nothing. (With `CC_AZMCP_AUTH=none`, the local test setting, it reports
`http-local-test-no-identity` instead, so a test setup is never mistaken for a hosted one.)

When `collection_run_azure` cannot reach the server, it answers an error that starts with one of these codes, and it
**writes no evidence and invents no observation**:

| Code | What happened | What to check |
| --- | --- | --- |
| `server_unreachable` | Nothing answered at the address, or something that is not Azure MCP Server answered (a gateway error, a wrong path). When a run is starting, the appliance tries to connect a second time, one second later; a tool call in the middle of a run is tried once. | The address in `CC_AZMCP_URL`; that the Azure MCP container is running. |
| `server_timeout` | The server did not finish its answer within `CC_AZMCP_READ_TIMEOUT_SECONDS`, counted for the whole answer. | `CC_AZMCP_READ_TIMEOUT_SECONDS`; the Azure MCP container's own log. |
| `server_auth` | Azure MCP Server refused the appliance's sign-in. The appliance asked for a fresh token once and was refused again, or its identity does not hold the application role. | `CC_AZMCP_AUDIENCE`; that the role `Mcp.Tools.ReadWrite.All` is assigned to the appliance's identity. |
| `identity_unavailable` | The container's identity endpoint gave no token, so nothing was sent to the server. | That the container app has the managed identity attached; `CC_AZMCP_IDENTITY_CLIENT_ID`. |
| `server_version` | The server that answered is not Azure MCP Server 3.0.0, or did not say which version it is. | The Azure MCP image and its digest. |
| `overloaded` | Another collection run was still using the connection after a wait of five seconds. The appliance has one connection and runs one collection at a time. | Wait for the other run to finish, then run it again. |

The first five codes are the ones ADR 0008 names. `overloaded` was added when the connection was reviewed: without
it, a second run would have waited for the first with no limit.

When one tool fails in the middle of a run, the run records that tool's code and carries on with the next one. An
observation that was not made is never filled in from an earlier one; a detector that needed it answers `unknown`,
which lowers coverage and never the score. The same goes for an answer the appliance cannot read or store (one that is
not valid JSON, is nested thousands of levels deep, or says nothing at all): that tool is recorded as `tool_error` and
the run carries on.

A tool call is never run twice. The one request the appliance sends a second time is one the server answered `401`
(sign-in refused): the server refused it before running anything, so sending it again with a fresh token cannot run a
tool twice. A call that timed out or lost its connection may already have been run, so it is not sent again.

## Signing in with Microsoft Entra

**Interim note: with sign-in off, which is the default, nobody is asked who they are.** Anyone who can reach the
port can read evidence and accept decisions as if they were a trusted person. Run the appliance only on a trusted lab
network until you turn sign-in on. Turning it on is a decision recorded in
[ADR 0004](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0004-entra-token-validation-on-api-and-mcp/). The defaults described here are decided, not open
(the owner's answers of 2026-10-25 and the amendment of 2026-10-26 are in that ADR): sign-in stays off by default on
this machine, and the appliance refuses to start without it on any other network address unless you opt out on purpose.

Three things make the default less exposed than it used to be. The server listens on `127.0.0.1` (this machine only)
unless `CC_BIND_HOST` says otherwise. With sign-in off it **refuses to start** on any other address (exit code 3, and
the message names the setting) unless you also set `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true`, a lab-only opt-out
whose long name is meant to be hard to set by accident; using it writes one `warning` line. The container image sets
`CC_BIND_HOST=0.0.0.0` and does **not** set the opt-out, so `docker run` with no settings now stops with that message
(owner decision of 2026-10-26, ADR 0004 amendment). To run the image, turn sign-in on (the settings below), or, in a lab
only, add `-e CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true` yourself. And `GET /api/health` reports `"auth": "off"` or
`"auth": "entra"` so you can see which one is running.

### What sign-in does

With `CC_AUTH_MODE=entra`, every route except `GET /api/health` needs `Authorization: Bearer <access token>` from
your Microsoft Entra tenant. The appliance checks the token's signature against your tenant's published signing keys
(RS256 only), its issuer, audience, expiry and not-before time (with a small clock skew), and that it was issued by
your tenant. Anything else gets `401` with `WWW-Authenticate: Bearer` and `{"error": {"code", "message"}}`; if the
signing keys cannot be fetched it answers `503` and tries again later (decided: an outage is the server's fault, so it
is not a `401`, and the request is never let through). Nothing about the token is logged or stored.
Background: [access tokens](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens) and
[claims validation](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation) on Microsoft Learn.

The tools for a person (`adr_accept`, `adr_retire`, `review_decide`, and `collection_run_azure` when a host is configured) take
`actorId` from the token's `oid` claim. You can leave `actorId` out; if you send one it must be the same object id,
or the call is refused. They also need a token a person signed in to get (it carries the scope `access_as_user`), so a
service or an agent that signs in as itself can read, ingest, propose and evaluate, but cannot accept or decide.
There is no list of allowed client applications. By default any valid token for your tenant and audience can call the
model tools (ADR 0004), so control who can obtain a token with "Assignment required" in step 4 below. To go further,
set `CC_AUTH_REQUIRED_ROLES` to one or more app role values (see "Optional app role" below): a token must then carry at
least one of them in its `roles` claim, or it gets `403` with a generic body that does not name the roles. It is one
gate for the whole service, checked after the token is valid, and it does not change the person-only rule above: a
person's delegated token still works for the person-only tools when it also carries the role.

### Settings

None of these is a secret: they are identifiers. Put them in the deployment's settings (Container Apps: the app's
environment variables). The shapes below use placeholder ids; use your own from step 2 of the next section.

| Setting | Required with `entra` | Example shape | Meaning |
| --- | --- | --- | --- |
| `CC_AUTH_MODE` | yes | `entra` | `off` (default) or `entra`. |
| `CC_ENTRA_TENANT_ID` | yes | `00000000-0000-0000-0000-000000000002` | Your directory (tenant) id. |
| `CC_ENTRA_AUDIENCE` | yes | `api://00000000-0000-0000-0000-000000000003 00000000-0000-0000-0000-000000000003` | Accepted `aud` values, space or comma separated: the Application ID URI and the client id of the API registration. Version 1.0 tokens carry the first, version 2.0 tokens the second, so list both. |
| `CC_ENTRA_HUMAN_SCOPE` | no | `access_as_user` | The scope a token needs to call a tool for a person. |
| `CC_ENTRA_CLOCK_SKEW_SECONDS` | no | `60` | Tolerance on `exp` and `nbf`; 0 to 300. |
| `CC_ENTRA_JWKS_CACHE_SECONDS` | no | `900` | How long signing keys are cached; 60 to 86400. |
| `CC_AUTH_REQUIRED_ROLES` | no | `CloudCrawler.Access` | App role values, comma or space separated. A token needs at least one in its `roles` claim, or the answer is `403`. Empty (the default) checks no role. Refused when `CC_AUTH_MODE` is `off`. |
| `CC_BIND_HOST` | no | `127.0.0.1` | The interface to listen on (an IP address). With sign-in off, anything but loopback is refused at start-up unless the next setting is `true`. |
| `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK` | no | empty | **Lab only.** `true` lets the server start with sign-in off on a non-loopback address. Refused when `CC_AUTH_MODE` is `entra`. The image never sets it. |

If `CC_AUTH_MODE=entra` is set without the tenant id or the audience, the appliance refuses to start and says which
setting is missing. If any `CC_ENTRA_*` setting (or `CC_AUTH_REQUIRED_ROLES`) is present while sign-in is `off`, it
also refuses to start, so a half-finished setup cannot look protected.

### What you do in Microsoft Entra, once

1. Open the [Microsoft Entra admin center](https://entra.microsoft.com), then Identity, Applications, App
   registrations, New registration.
2. Name: `HCW Cloud Crawler API`. Supported account types: "Accounts in this organizational directory only
   (single tenant)". Leave Redirect URI empty. Select Register. On the Overview page, copy the "Application (client)
   ID" and the "Directory (tenant) ID": these are the values for `CC_ENTRA_AUDIENCE` and `CC_ENTRA_TENANT_ID`.
3. Open Expose an API. Next to "Application ID URI" select Add and accept the suggested `api://<client id>` value.
   Select Add a scope: Scope name `access_as_user`; Who can consent "Admins and users"; Admin consent display name
   `Act as the signed-in user`; Admin consent description `Lets the website call Cloud Crawler as the signed-in
   user.`; State "Enabled". The audience setting should list both the `api://...` value and the client id.
4. Open Identity, Applications, Enterprise applications, select `HCW Cloud Crawler API`, Properties, set "Assignment
   required?" to Yes, and Save. Then Users and groups, Add user/group, and add only the people allowed to use the
   appliance. Without this, any user in your tenant can obtain a token for the API.
5. Put TLS in front of the appliance (Container Apps ingress does this) so tokens never travel over plain HTTP, and
   list its public host name in `CC_ALLOWED_HOSTS`.
6. Set the settings in the table above, redeploy, and confirm that `GET /api/health` shows `"auth": "entra"` and that
   `POST /mcp` without a token answers `401`.
7. Make the client (the website) request tokens for the scope `api://<client id>/access_as_user`.

**Optional app role.** To require a role as well: in the app registration open App roles, Create app role. Display name
`Use Cloud Crawler`; Allowed member types "Both (Users/Groups + Applications)"; Value `CloudCrawler.Access`;
Description `Lets a user or a service call Cloud Crawler.`; leave "Do you want to enable this app role?" ticked. The role
value must differ from the scope name `access_as_user`, because Entra refuses an app that uses one value for both. Then
in step 4 assign the role to the people (or a group) when you add them, and set `CC_AUTH_REQUIRED_ROLES=CloudCrawler.Access`.
A service that signs in as itself gets the role from an application permission an administrator grants it
([app roles](https://learn.microsoft.com/en-us/entra/identity-platform/howto-add-app-roles-in-apps)).

Details: [register an application](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app),
[expose a web API](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-configure-app-expose-web-apis)
and [restrict an app to assigned users](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/assign-user-or-group-access-portal).
The short sandbox runbook that follows was run against a real tenant on 2026-10-26; `VALIDATION.md` says what that run
showed and what is still not verified.

### Checking sign-in against a real tenant

Do this once, in a **sandbox** Microsoft Entra tenant, before you trust sign-in for anyone else. It needs no Terraform
(this repository has none) and creates one app registration, which step 8 deletes. CI does not run it. It was run once,
on 2026-10-26 with the owner's authorisation, in the owner's demo tenant, and every expected answer below matched
([the result](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/8#issuecomment-6409098598)); `VALIDATION.md`
lists what that run covered and what it did not. A result in one directory says nothing about yours, so run it in your
own sandbox tenant too. You need the [Azure CLI](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli),
`curl.exe` (Windows 10 and later include it), [uv](https://docs.astral.sh/uv/), a clone of this repository, and an
account that may create app registrations in the sandbox tenant (the Application Administrator role is enough). The
commands are PowerShell. Steps 1, 2, 3, 5 and 8 use one window, so its variables stay; steps 4, 6 and 7 use a second
window opened in the repository folder.

**What you are checking.** Entra puts the delegated scope `access_as_user` in the token's `scp` claim and the app role
`CloudCrawler.Access` in its `roles` claim. The two values are deliberately different: Entra refuses an app whose role
and scope share one value, which is the mistake the Cloud Assessor run hit, and `tests/unit/test_runbook.py` fails if
they ever match here.

#### Step 1. Create the app registration, its role and its scope

```powershell
az login
$name = 'HCW Cloud Crawler API (sandbox)'; $roleValue = 'CloudCrawler.Access'; $scopeValue = 'access_as_user'
$app = az ad app create --display-name $name --sign-in-audience AzureADMyOrg --query appId -o tsv
$obj = az ad app show --id $app --query id -o tsv
$role = @{ id = [guid]::NewGuid().ToString(); value = $roleValue; displayName = 'Use Cloud Crawler'; description = 'Lets a user or a service call Cloud Crawler.'; isEnabled = $true; allowedMemberTypes = @('User', 'Application') }
$scope = @{ id = [guid]::NewGuid().ToString(); value = $scopeValue; type = 'User'; isEnabled = $true; adminConsentDisplayName = 'Act as the signed-in user'; adminConsentDescription = 'Lets the caller use Cloud Crawler as the signed-in user.'; userConsentDisplayName = 'Act as you'; userConsentDescription = 'Lets the app use Cloud Crawler as you.' }
$body = @{ identifierUris = @("api://$app"); appRoles = @($role); api = @{ requestedAccessTokenVersion = 2; oauth2PermissionScopes = @($scope) } } | ConvertTo-Json -Depth 6
$file = Join-Path $env:TEMP 'cc-api-app.json'; Set-Content -Path $file -Value $body
az rest --method PATCH --uri "https://graph.microsoft.com/v1.0/applications/$obj" --headers 'Content-Type=application/json' --body "@$file"
```

You should see no error and no output after the last command (Microsoft Graph answers "204 No Content"). An error that
mentions a duplicate or conflicting value means the role and the scope share a value: stop and fix `$roleValue`.

#### Step 2. Create the service principal, assign yourself the role, let the Azure CLI ask for the scope

A service principal (the tenant's own copy of the app, which is where role assignments live) comes first. Then you give
yourself the role, so your token carries it, and pre-authorize the Azure CLI's public application id
`04b07795-8ddb-461a-bbee-02f9e1bf7b46` for the scope, so it can request a token without a consent screen (see
[the Microsoft Learn example](https://learn.microsoft.com/en-us/azure/azure-sovereign-clouds/private/foundry-local/how-to-configure-authentication#step-4-authorize-azure-cli);
never do this outside a sandbox).

```powershell
$sp = az ad sp create --id $app --query id -o tsv; $me = az ad signed-in-user show --query id -o tsv
Set-Content -Path $file -Value (@{ principalId = $me; resourceId = $sp; appRoleId = $role.id } | ConvertTo-Json)
az rest --method POST --uri "https://graph.microsoft.com/v1.0/servicePrincipals/$sp/appRoleAssignedTo" --headers 'Content-Type=application/json' --body "@$file" --query appRoleId -o tsv
Set-Content -Path $file -Value (@{ api = @{ preAuthorizedApplications = @(@{ appId = '04b07795-8ddb-461a-bbee-02f9e1bf7b46'; delegatedPermissionIds = @($scope.id) }) } } | ConvertTo-Json -Depth 6)
az rest --method PATCH --uri "https://graph.microsoft.com/v1.0/applications/$obj" --headers 'Content-Type=application/json' --body "@$file"
```

You should see one line, the role's id (a GUID). If the first `az rest` says the service principal does not exist yet,
wait ten seconds and run that line again.

#### Step 3. Read back what Entra now holds

```powershell
az ad app show --id $app --query '{appRoles: appRoles[].value, scopes: api.oauth2PermissionScopes[].value, tokenVersion: api.requestedAccessTokenVersion, identifierUris: identifierUris}' -o json
```

Expect `appRoles` to be `["CloudCrawler.Access"]`, `scopes` to be `["access_as_user"]` (two different values),
`tokenVersion` to be `2`, and `identifierUris` to be `["api://<the application id>"]`.

#### Step 4. Start the appliance with sign-in on (second window)

```powershell
uv sync --frozen --all-packages
$tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'HCW Cloud Crawler API (sandbox)' --query '[0].appId' -o tsv
$env:CC_AUTH_MODE = 'entra'; $env:CC_ENTRA_TENANT_ID = $tenant; $env:CC_ENTRA_AUDIENCE = "$app api://$app"; $env:CC_AUTH_REQUIRED_ROLES = 'CloudCrawler.Access'; $env:PORT = '8080'
uv run --frozen python -m cloud_crawler_appliance
```

Leave it running. It listens on `127.0.0.1` only and writes short JSON event lines, never content.

#### Step 5. Make the calls (first window)

The token stays in a variable and is never printed; do not paste it anywhere.

```powershell
$base = 'http://127.0.0.1:8080'; $tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'HCW Cloud Crawler API (sandbox)' --query '[0].appId' -o tsv
$good = az account get-access-token --tenant $tenant --scope "api://$app/access_as_user" --query accessToken -o tsv
$wrong = az account get-access-token --tenant $tenant --resource-type arm --query accessToken -o tsv
$rpc = Join-Path $env:TEMP 'cc-rpc.json'; Set-Content -Path $rpc -Value '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
$mcp = @('-H', 'Content-Type: application/json', '-H', 'Accept: application/json, text/event-stream')
$h = curl.exe -s "$base/api/health" | ConvertFrom-Json
"1 health, no token          (expect True entra): " + $h.ok + ' ' + $h.auth
"2 mcp, no token             (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' $mcp --data-binary "@$rpc" "$base/mcp")
"3 route, junk token         (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' -H 'Authorization: Bearer not-a-token' "$base/api/nope")
"4 route, wrong audience     (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' -H "Authorization: Bearer $wrong" "$base/api/nope")
"5 route, valid token        (expect 404): " + (curl.exe -s -o NUL -w '%{http_code}' -H "Authorization: Bearer $good" "$base/api/nope")
"6 mcp tools/list, valid     (expect 200): " + (curl.exe -s -o NUL -w '%{http_code}' $mcp -H "Authorization: Bearer $good" --data-binary "@$rpc" "$base/mcp")
```

Line 5 answers `404` because the token passed every check and the route simply does not exist. A `401` there means a check
failed (add `-i` to a call to see `WWW-Authenticate`), and a `403` means the token has no `CloudCrawler.Access` role in
its `roles` claim. Optional extra: it asks a person-only tool about a decision that does not exist, so the reply is
`not_found` (the token counted as a signed-in person) and not `forbidden`:

```powershell
Set-Content -Path $rpc -Value '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"adr_accept","arguments":{"decisionId":"dec_none"}}}'
curl.exe -s $mcp -H "Authorization: Bearer $good" --data-binary "@$rpc" "$base/mcp"
```

Expect text containing `not_found: no such decision`.

#### Step 6. Check the role gate says no (second window, then first window)

In the second window press Ctrl+C, then restart with a role your token does not have:

```powershell
$env:CC_AUTH_REQUIRED_ROLES = 'CloudCrawler.NotAssigned'; uv run --frozen python -m cloud_crawler_appliance
```

In the first window:

```powershell
"7 route, valid token, other role required (expect 403): " + (curl.exe -s -w ' %{http_code}' -H "Authorization: Bearer $good" "$base/api/nope")
```

Expect `{"error":{"code":"forbidden","message":"this identity is not allowed to use the service"}} 403`. The body does not
name any role.

#### Step 7. Check the start-up refusal (optional, second window)

Press Ctrl+C, then ask for the unsafe combination: sign-in off, every network interface.

```powershell
Remove-Item Env:CC_ENTRA_TENANT_ID, Env:CC_ENTRA_AUDIENCE, Env:CC_AUTH_REQUIRED_ROLES; $env:CC_AUTH_MODE = 'off'; $env:CC_BIND_HOST = '0.0.0.0'
uv run --frozen python -m cloud_crawler_appliance; "exit code: $LASTEXITCODE"
```

Expect one line starting `{"event": "startup_refused"` that names `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK`, then
`exit code: 3`. Nothing listened on the network.

#### Step 8. Clean up

Press Ctrl+C in the second window if something still runs. Then, in the first window, delete the app registration (this
also removes its service principal and role assignment) and the local files and variables:

```powershell
az ad app delete --id $app; Remove-Item $file, $rpc; Remove-Item Env:CC_*; Remove-Item Variable:good, wrong
```

Entra keeps a deleted app registration for 30 days; that is harmless in a sandbox. To check, run `az ad app list
--display-name 'HCW Cloud Crawler API (sandbox)' --query '[].appId'` and expect `[]`.

If any line differs from what is written, do not turn sign-in on for anyone else. Open an issue with the line number and
the status code only: never paste a token, a tenant id or an application id. What this runbook can and cannot prove is
listed in `VALIDATION.md`.

## Releasing the engine

The AddOn adopts the engine as the wheel attached to a GitHub Release of
this repository, pinned by URL and sha256 (ADR 0002). A release is one tag, and
**a `v*` tag can never be moved or deleted once it is pushed** (see "Branch
and tag protection"). Releases are listed at
[github.com/saulpatinojr/HCW-CloudCrawler_App/releases](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases);
a release's page (for example `v0.5.0`) appears there only at the very end of a successful run (until then no release is visible to
the public).

**What the checks can and cannot do.** The checks below run on GitHub *after*
you push the tag. They stop a bad tag from being *published*; they cannot
un-push it, so a wrong tag stays for ever and the only way forward is the next
version (or, as a last resort, the recovery below). That is why the dry run (step 2) comes first: it runs the same
checks against `main` without a tag. It is a rehearsal, not a guarantee. It cannot reproduce:

- **A tag on an older commit.** The workflow that runs for a tag is the copy stored *in the tagged commit*. A tag on a
  commit from before these checks existed would run that older workflow, without them, and nothing inside a workflow can
  detect that about itself. Step 3 therefore checks, before the tag exists, that the commit is the tip of `main` and
  that a dry run with attestations was green on exactly that commit (`scripts/pre-tag-check.py`).
- **The tag event itself.** The dry run never runs the `release` or `pypi` jobs. Whether GitHub starts the workflow for
  the tag, whether the workflow's token may create, check and publish the release, and the attestation fields for a tag
  (the dry run checks the same flags against `refs/heads/main`) are first exercised by the real tag. If the `release` job
  fails, its error lines say what to do (see "If a release goes wrong").
One more limit, of the check rather than of the dry run: it refuses a changelog date that is *in the future*, but a date
that is merely old (more than a week) only gives a warning, because the release page will show that date and fixing it is
up to you.

**What a tag does.** One workflow, `publish-core.yml`, starts only for a tag of the exact form
`vMAJOR.MINOR.PATCH` (so `vtest` or `v0.1.0-rc.1` start nothing; the format is also checked by the guard). It runs four jobs in a fixed
order, and the release becomes public only as the very last step of the third:

1. `build` (read-only): `scripts/check-release-version.py` checks the tag, the
   versions and the changelog (details below); the wheel and the sdist are built;
   `scripts/verify-core-wheel.py` verifies the wheel (the engine, the MIT licence text
   byte for byte as the root `LICENSE`, no cloud SDK, no HTTP client, no Azure
   endpoint, pydantic as its only requirement); a CycloneDX
   SBOM (the engine's locked runtime dependencies), the release notes and a list of
   sha256 checksums are written. Everything is kept as one workflow artifact.
2. `attest` (may sign, cannot write to the repository): attests provenance and the
   SBOM for the wheel and the sdist, then verifies the attestations. A new attestation can take a
   while to become readable, so the check retries with growing pauses for up to about four minutes in total.
   It also saves the signed provenance as a file, `cloud_crawler_core-<version>.intoto.jsonl` (the provenance file:
   proof of which workflow, tag and commit built the wheel and the sdist, one signed record per line), checks that
   the file verifies both downloads, and keeps it as the workflow artifact `cloud-crawler-core-provenance`. Nothing
   is signed with a stored key: the job's short-lived sign-in token gets a one-time signing certificate.
3. `release` (the only job that can write to the repository, tag runs only):
   re-checks the checksums, verifies the attestations and the provenance file again, creates the release as a
   **draft** (not visible to the public) with the four files, re-reads the draft by its id until all four files are
   `uploaded` (GitHub's states are `uploaded` and `open`; it waits up to about two minutes), checks that the draft
   holds exactly `cloud_crawler_core-<version>-py3-none-any.whl`,
   `cloud_crawler_core-<version>.tar.gz`, `cloud-crawler-core.cdx.json` and
   `cloud_crawler_core-<version>.intoto.jsonl`, and that the tag still points at the commit that was built, and only
   then makes it public. A failure before that last request leaves no public release. After it, the job reads the
   release again for up to about two minutes, because GitHub's answer can be lost or a moment old.
4. `pypi` (tag runs only): nothing is published to PyPI unless the repository
   variable `PYPI_ENABLED` is `true` (it is not set).

The same tag also starts a second workflow, `publish-images.yml`, which publishes the appliance image. It is
separate from the four jobs above and is switched off until the owner turns it on; see "Releasing the image" below.

Two things about what is checked. First, GitHub reports a sha256 ("digest") for each uploaded file, and the job compares
it with the attested file. When GitHub reports none, the job waits for it (up to about two minutes) and then stops with
nothing public: GitHub's immutable releases setting is on here, so a file cannot be corrected after publication. Second, the SBOM file `cloud-crawler-core.cdx.json` is not a subject of any attestation. The attestation
covers the wheel and the sdist, with the SBOM as the attested statement about them (predicate type
`https://cyclonedx.org/bom`); the file on the release is covered by the sha256 list. To compare the two by hand, run
`gh attestation verify <wheel> --repo saulpatinojr/HCW-CloudCrawler_App --predicate-type https://cyclonedx.org/bom --format json`
and look at `verificationResult.statement.predicate` (GitHub documents that structure; this comparison has not been run
here).

The attestation check names the exact workflow file, the exact tag and the exact
commit (`gh attestation verify ... --signer-workflow --source-ref --source-digest`).
Without those, an attestation made by an earlier dry run of the same bytes would also
pass.

**The provenance file on the release (from the first release after `v0.1.1`).** The same provenance that GitHub keeps
in its attestation store is also attached to the release as `cloud_crawler_core-<version>.intoto.jsonl`, so the proof
sits next to the download and can be checked without asking GitHub for it. The name matters:
[OpenSSF Scorecard's Signed-Releases check](https://github.com/ossf/scorecard/blob/main/docs/checks.md#signed-releases)
(a public score for how a project protects its releases) reads only the names of the files on the five newest
releases, and counts a file ending `.intoto.jsonl` as provenance. Proof kept only in GitHub's store does not count,
which is why `v0.1.0` and `v0.1.1` score 0; the score is an average, so it rises with each new release. The file is
not in the sha256 list (it is made after the list): it is covered by its own signature, which the `attest` and
`release` jobs both check, and it holds only the provenance, not the SBOM attestation. The SBOM file
`cloud-crawler-core.cdx.json` is not named in it either; only the wheel and the sdist are.

**The check that cannot be skipped in a pull request** is
`scripts/check-release-version.py`. On every pull request it fails when the engine's
`pyproject.toml`, the appliance's `pyproject.toml`, the two `__version__` constants
and the two `uv.lock` entries do not all name the same `X.Y.Z`. For a tag, and for
the dry run (which takes the tag to be `v` plus that version), it also requires that
the tag is `v` plus that version; that `CHANGELOG.md` has exactly one
`## [X.Y.Z] - YYYY-MM-DD` section, with a date that exists and is not in the future
(one day of slack for time zones) and with real entries (not just headings, comments or
link definitions); that nothing is left under Unreleased (`## [Unreleased]`, in any
letter case, with or without brackets); that the tagged commit is on `main`; that the
build produced exactly the wheel and the sdist for that version; and, in the dry run
only, that the tag does not exist yet. To release a new version, change all six places
in one pull request (`make lock` updates `uv.lock`).

### Release steps

1. **Check the changelog, and the pull requests.** `CHANGELOG.md` has the `## [0.5.0] - 2026-12-28` section holding
   everything that ships, and nothing under `[Unreleased]`. If you tag on a different day, change the date in that heading
   in a pull request first (the notes come from that section; a tag is refused while `[Unreleased]` has entries or the
   section has no valid date, and a date more than a week old only gives a warning). Keep both `pyproject.toml` files,
   both `__version__` constants and `uv.lock` at the same version. Then merge or close every open pull request that
   changes `.github/workflows/`, and do not merge a new one between the dry run and the tag: GitHub does not let a
   token without workflow permission create or change a release whose target commit modifies `.github/workflows/`
   compared with the default branch ([GitHub documentation](https://docs.github.com/en/rest/releases/releases)), and it
   answers 404 or 403. The release job uses such a token.
2. **Dry run on `main`, with attestations. This step is required, not optional.** It publishes nothing, writes no tag and
   no release, and runs only on the `main` branch. bash or PowerShell, with the GitHub CLI signed in:

   ```bash
   gh workflow run publish-core.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main -f attest=true
   ```

   Open [the Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/publish-core.yml)
   and wait until **both** `build` and `attest` are green on the commit you are going to tag. The summary shows the release
   notes a tag would publish and the sha256 of the wheel, the sdist and the SBOM; the three files are kept in the artifact
   `cloud-crawler-core-release-files`, and the provenance file the dry run made (it names `refs/heads/main`, so it is
   a rehearsal and is never attached to a release) in the artifact `cloud-crawler-core-provenance`. The `attest` job is why this step is required: the attestation steps are the one
   part nothing else can rehearse, and if they fail on the real tag, that tag is lost for good. The price is two permanent
   entries in the public signing log that name `refs/heads/main`; they cannot be mistaken for a release, because the tag
   run only accepts attestations for `refs/tags/v0.5.0`. Without `-f attest=true` only `build` runs, which is a
   cheaper check of the changelog and the build but does not satisfy step 3. If the run is red, read the message, fix
   `main` in a pull request, and run this step again.

   **Once image publishing is switched on** (the repository variable `DOCKERHUB_ENABLED` is `true`; see "Releasing
   the image"), the tag also publishes the appliance image, so the image's own dry run must be green on the same
   commit too. bash or PowerShell:

   ```bash
   gh workflow run publish-images.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main
   ```

   Wait until its `dry-run` job is green on
   [its Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/publish-images.yml).
   While `DOCKERHUB_ENABLED` is not `true`, the tag publishes no image and this extra dry run is not needed.
3. **Check, then tag the commit the dry run built.** Do not tag whatever `git pull` gives you. `main` may have moved since
   the dry run, and a tag on an older commit would run that commit's older workflow. PowerShell, from your clone of this
   repository:

   ```powershell
   git switch main
   git pull origin main
   $sha = git rev-parse origin/main
   uv run python scripts/pre-tag-check.py --sha $sha --tag v0.5.0
   ```

   (`git pull` only brings your copy up to date; what gets tagged is `$sha`.) The check prints `ok:` lines and ends with
   `safe to tag`, or prints `error:` lines and ends with `NOT safe to tag`. It fails unless `$sha` is a full commit id
   that is the tip of `origin/main` (or is identical to the tip in `.github` and `scripts`), unless a dry run on `main`
   was green for exactly that commit with `build` **and** `attest` successful, and unless the tag does not exist in your
   clone. It also reads the repository variable `DOCKERHUB_ENABLED`: when it is `true`, the check fails unless a dry
   run of `publish-images.yml` was green for exactly that commit too; when it is not, the check prints that this tag
   publishes no image. If `main` has moved since the dry run, run step 2 again first. Only after `safe to tag`:

   ```powershell
   git tag -a v0.5.0 $sha -m "cloud-crawler-core 0.5.0"
   git push origin v0.5.0
   ```

4. **Check the result.** The run for the tag is green (all of `build`, `attest` and `release`), and
   [the release page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases/tag/v0.5.0)
   lists four assets: `cloud_crawler_core-0.5.0-py3-none-any.whl`,
   `cloud_crawler_core-0.5.0.tar.gz`, `cloud-crawler-core.cdx.json` and the provenance file
   `cloud_crawler_core-0.5.0.intoto.jsonl`. (`v0.1.0` and `v0.1.1` list three: the provenance file is attached from
   `v0.2.0` on.) To check where a wheel came from, download it and run
   (bash or PowerShell):

   ```bash
   gh attestation verify cloud_crawler_core-0.5.0-py3-none-any.whl --repo saulpatinojr/HCW-CloudCrawler_App --signer-workflow saulpatinojr/HCW-CloudCrawler_App/.github/workflows/publish-core.yml --source-ref refs/tags/v0.5.0
   ```

   To check the wheel against the provenance file instead of asking GitHub, download the wheel and the
   `.intoto.jsonl` file into one folder and run this there (bash or PowerShell; it prints `Verification succeeded!`,
   and an error that starts `Error: verifying with issuer` means the wheel is not the one that was built):

   ```bash
   gh attestation verify cloud_crawler_core-0.5.0-py3-none-any.whl --repo saulpatinojr/HCW-CloudCrawler_App --bundle cloud_crawler_core-0.5.0.intoto.jsonl --signer-workflow saulpatinojr/HCW-CloudCrawler_App/.github/workflows/publish-core.yml --source-ref refs/tags/v0.5.0
   ```

   **Not recorded as run** in that form. What was run is recorded in `VALIDATION.md`
   ("The provenance file on the release").

5. **The AddOn adopts it by itself.** The AddOn already pins `v0.1.1`, so its `core-update.yml` (it runs every six
   hours, or when started by hand) opens the pull request that moves the pin to the new release. Only the very first
   adoption was made by hand; the next section records how.

### Adopting 0.1.0 in the AddOn (first time)

**This was done once, on 2026-10-26, and is kept as a record.** The AddOn has carried a `# CORE_REF` line ever since
(it pins `v0.1.1` today), so a new release needs none of the steps below. The text is as it was written before that
first adoption.

The AddOn's
[`core-update.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_AddOn/blob/main/.github/workflows/core-update.yml)
runs every six hours and when started by hand, but it only *bumps* a pin that already exists. Today the AddOn's
`pyproject.toml` has no line carrying `# CORE_REF`, so the workflow ends with the notice "no CORE_REF in pyproject.toml:
the engine is not adopted yet; nothing to bump" and opens no pull request. The first pin is made by hand, once:

1. In a clone of `HCW-CloudCrawler_AddOn`, create a branch and add this line to the `dependencies` list in `pyproject.toml`
   (one line, with the comment at the end; the workflow reads it):

   ```text
   "cloud-crawler-core @ https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases/download/v0.1.0/cloud_crawler_core-0.1.0-py3-none-any.whl",  # CORE_REF v0.1.0
   ```

2. Run `uv lock` (it records the wheel's sha256 in `uv.lock`), then `uv run ruff check .` and `uv run pytest -q`, commit
   `pyproject.toml` and `uv.lock`, and open a pull request.
3. Add this entry at the top of "What changed" in the AddOn's `UPSTREAM.md` (until 2026-12-21 `docs/whats-new-upstream.md`), in the same pull request
   (change the date if you tagged on another day):

   ```markdown
   ### 2026-10-25: App release v0.1.0 (engine cloud-crawler-core 0.1.0), first adoption

   - The App published its first GitHub Release, `v0.1.0`: the engine wheel
     `cloud_crawler_core-0.1.0-py3-none-any.whl`, the sdist, and a CycloneDX SBOM `cloud-crawler-core.cdx.json`, with
     provenance and SBOM attestations for the wheel and the sdist (check with `gh attestation verify <file>
     --repo saulpatinojr/HCW-CloudCrawler_App --signer-workflow
     saulpatinojr/HCW-CloudCrawler_App/.github/workflows/publish-core.yml --source-ref refs/tags/v0.1.0`).
   - Reaches this repository? Yes, once, by hand: `pyproject.toml` now pins the wheel by URL with a `# CORE_REF v0.1.0`
     line and `uv.lock` records its sha256. `core-update.yml` had nothing to bump before this line existed; from now on it
     opens a pull request for each new App release within six hours.
   - The engine is unchanged by the release machinery; the release is made by one workflow, `publish-core.yml`.
   ```

4. After the pull request is merged, `gh workflow run core-update.yml --repo saulpatinojr/HCW-CloudCrawler_AddOn`
   (bash or PowerShell) should answer "already at v0.1.0". Later App releases then arrive as bump pull requests.

### If a release goes wrong

The tag stays (it cannot be deleted), so version `0.5.0` can only ever mean the commit it was pushed on.
**What "Re-run failed jobs" does:** it runs the workflow file *as it is in the tagged commit*, and it reuses
the files built by that run. A fix merged to `main` afterwards cannot reach it. So a re-run helps only when the failure
was temporary (a network error, a GitHub outage); it cannot fix a mistake in the workflow, the scripts or the changelog.

**One rule: a published release is never deleted or changed. Leave it as it is, and ship the next version if it is
wrong.** GitHub's [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)
setting is on here (read on 2026-12-31): it locks the files and the tag of a release when it is published, and the tag of
a deleted one can never be used for a release again.

**If the `release` job fails, read its error lines first** (they are also in the run's summary). They say what stopped
it and whether the job had already sent the request that makes the release public. A job that timed out or was cancelled
may leave no message: then the release may be public too. In every case open the
[Releases page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases) and look at the entry for the tag:

- **Marked "Draft"** (only people who can write to the repository see it): it is not public. Open it, choose "Delete this
  release" (the tag stays), then "Re-run failed jobs" if the cause was temporary. The job never touches a release that
  exists and never replaces a file, so a leftover draft makes a re-run stop with a message saying so.
- **Not marked "Draft"**: it is published, by the job or by a person. Leave it, and check it with the commands under
  "Checking a public release by hand" below.
- **No entry**: nothing was created. "Re-run failed jobs" if the cause was temporary.

| What happened | What the public sees | What to do |
| --- | --- | --- |
| `build` or `attest` failed | No release at all | If the cause was temporary, "Re-run failed jobs". Otherwise see "Publishing by hand" below if the artifact and the attestations exist, or fix `main` and ship the next version (all six version places and a changelog section). |
| `release` failed, and the entry is marked "Draft" or there is none | No release | Delete the draft if there is one (above). Then "Re-run failed jobs" if temporary; if GitHub refused with 403 or 404, see "Publishing by hand"; otherwise ship the next version. |
| `release` failed, timed out or was cancelled, and the entry is not marked "Draft" | A public release | Leave it as it is and check it by hand (below). If the check passes, the release is complete. If not, ship the next version. |
| `release` succeeded, `pypi` failed (only if `PYPI_ENABLED` is `true`) | The release is complete and public | Fix the PyPI side and "Re-run failed jobs" (only `pypi` runs). |
| A release went public with a wrong file | A wrong release | The AddOn may already have pinned the wheel's sha256, and the release is locked. Leave it as it is, fix `main`, and ship the next version. |

**Checking a public release by hand.** Use this when a release is public but the `release` job did not finish, so nobody
saw it say that the four files are right. It only reads. The same four lines work in PowerShell and in bash, from a clone
of this repository on `main`; put the version in place of `0.5.0`:

```bash
git fetch --tags origin
gh release download v0.5.0 --repo saulpatinojr/HCW-CloudCrawler_App -D check/dist -p "*.whl" -p "*.tar.gz"
gh release download v0.5.0 --repo saulpatinojr/HCW-CloudCrawler_App -D check/provenance -p "*.intoto.jsonl"
python scripts/release-publish.py verify-attestations --dir check/dist --repo saulpatinojr/HCW-CloudCrawler_App --workflow .github/workflows/publish-core.yml --source-ref refs/tags/v0.5.0 --source-digest "$(git rev-parse 'v0.5.0^{commit}')" --provenance-dir check/provenance
```

It worked when the last command prints six lines that start with `verified` and no line that starts with `error`. It needs
Python 3.15. The release page must also list the fourth file, `cloud-crawler-core.cdx.json`. Delete the folder `check`
afterwards. If `PYPI_ENABLED` is `true`, the `pypi` job did not run either: "Re-run failed jobs" does not help,
because it starts with the `release` job, which stops at a release that exists; the next version reaches PyPI.

**Publishing by hand, when the tag is burned but the built and attested files are fine.** Use this instead of shipping
the next version when `build` and `attest` were green on the tag run, the `release` job could not publish, and no release for the tag was ever
public. It creates the release for the same tag from the same files, with your own GitHub sign-in instead of the workflow's
token. The run's artifact is kept for 90 days. bash (Git Bash on Windows works), from a clone of this repository on `main`,
with the id of the tag run from `gh run list --repo saulpatinojr/HCW-CloudCrawler_App --workflow publish-core.yml --event push --limit 5`
(use the run for `v0.5.0`; call its id `RUN`):

```bash
gh run download RUN --repo saulpatinojr/HCW-CloudCrawler_App -n cloud-crawler-core-release-files -D release-files
gh run download RUN --repo saulpatinojr/HCW-CloudCrawler_App -n cloud-crawler-core-provenance -D release-files/provenance
(cd release-files && sha256sum --check --strict SHA256SUMS)
python scripts/release-publish.py verify-attestations --dir release-files/dist --repo saulpatinojr/HCW-CloudCrawler_App --workflow .github/workflows/publish-core.yml --source-ref refs/tags/v0.5.0 --source-digest "$(git rev-parse 'v0.5.0^{commit}')" --provenance-dir release-files/provenance
python scripts/release-publish.py publish --repo saulpatinojr/HCW-CloudCrawler_App --tag v0.5.0 --source-digest "$(git rev-parse 'v0.5.0^{commit}')" --dir release-files
```

The second download is the provenance file, which exists only for a tag run made after `v0.1.1` (the script refuses to
publish without it). The last command is the same code the workflow runs: draft first, the four files checked, then public. If GitHub answers
with a message about workflows, run `gh auth refresh -s workflow` and try again. Nothing here changes the tag.

**Last resort: lifting the tag rule.** That a `v*` tag cannot be moved or deleted is a *repository rule* (the ruleset
"Protect release tags"), not a law of GitHub. The owner can lift it under
[Settings, Rules, Rulesets](https://github.com/saulpatinojr/HCW-CloudCrawler_App/settings/rules), and the
`repository-admin` task `protect-release-tags` re-applies it afterwards. **Decision recorded here: do not lift it.** The only
case that would justify it is a tag that points at the wrong commit, with no release for it ever public and nothing pinned to
it (then the tag could be deleted and created again on the right commit, and the rule restored at once). If any release for
the tag was ever public, ship the next version instead.

To see whether immutable releases are on, run `gh api repos/saulpatinojr/HCW-CloudCrawler_App/immutable-releases`; it
answered `"enabled":true` on 2026-12-31. The draft-then-publish order here is the order GitHub recommends for that setting.

## Releasing the image

The appliance image is the packaged copy of this program that a hosting service can run. It is published to Docker
Hub (a public registry of images) as `docker.io/hybridcloudworks/img-cc-appliance-app` by the workflow
`.github/workflows/publish-images.yml`
([ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/), decision 5).

> **Status: in use.** The first image, `v0.2.1`, was published on 2026-12-26 after a green dry run, and publishing is
> switched on. The newest is `v0.4.1`, published on 2026-12-27. The tests check the files as text and run the scripts against stand-ins.

**What starts it, and what each start does.**

- **Run workflow (a manual run) is a dry run.** It builds the image on GitHub's runner, proves that it behaves as
  promised (`scripts/image-proofs.sh`: it refuses to start with a client secret present, refuses to start without
  sign-in, runs as user 10001 and not as root, carries no pip, no Node.js and no cloud SDK, and starts on a read-only
  file system), scans it for known vulnerabilities (`scripts/scan-image.sh`, the same scan as the weekly one) and
  stops. It cannot publish: that job may only read the repository, and it never logs in anywhere.
- **Only a pushed version tag publishes**, and only while the repository variable `DOCKERHUB_ENABLED` is `true`. A
  repository variable is a named setting stored on the repository; this one is the on/off switch. The tag is the
  same `vMAJOR.MINOR.PATCH` tag that releases the engine, so one tag releases both.

**What the publishing job does, in order.** It checks the tag against every place that names the version. It logs
in to Docker Hub through an **OIDC connection**: GitHub proves which repository, workflow and tag is asking, and
Docker hands back a token that lasts fifteen minutes. No password or access token is stored anywhere. Before it
builds anything, it asks Docker Hub whether this version's tag already exists, and stops if it does, so a published
version is never rebuilt or moved. It builds the
image once and pushes it **by digest with no tag** (a digest is the image's checksum, `sha256:` and 64 characters,
which names exactly one image for ever). It pulls that exact digest back, runs the same proofs and the same scan on
it, and signs it with **cosign** (a signing tool; "keyless" means it gets a one-time certificate that names this
workflow and tag, so there is no signing key to keep or lose), attaching a signed statement of which run built it.
It verifies the signature. Only then does it give the digest two tags, `v<version>` and `sha-<commit>`. The run's
summary prints the digest to deploy and the command that checks its signature.

**It does not touch the engine release.** `publish-core.yml` and `publish-images.yml` both start on the tag and
share nothing. The image workflow never writes to the repository or to the GitHub Release, so the release page still
holds exactly the engine's four files. Either one can succeed when the other fails.

**Two things to know before the first tag.**

- **The first real version tag is the first time the login, the push, the signing and the verification run at
  all.** The Docker Hub rule you create in step 2 trusts version tags only, so a run on `main` cannot log in, and a
  dry run therefore cannot rehearse those steps. If one of them fails on the tag, that version gets no published
  image. The engine wheel is not affected, because it is released by the other workflow. The fix is merged to
  `main` and the image ships with the next version.
- **A published image cannot be taken back.** Anyone can pull it at once. Its tag can be removed on Docker Hub, but
  whoever pulled it by digest keeps it. That is why a manual run publishes nothing and the tag is yours to push.

### Before the first image release, once

These steps are yours: they need your Docker and GitHub accounts. The Docker pages could not be opened from the
session that wrote this. Step 2 describes the ruleset screen as it looked on 2026-12-18 in your own screenshots of
the sibling NetworkEyes connection, which works with the same kind of subject claim; step 1 is the click path
recorded for the sibling repositories and was not re-checked. Docker's own guide is
[OIDC connections](https://docs.docker.com/security/authentication/oidc-connections/create-manage/) (a link taken
from the NetworkEyes App's workflow, not opened here). If a page looks different, stop and ask before guessing.

Do step 1 before step 2: in the ruleset the repository is chosen from a list, not typed, so it has to exist first.

1. **Create the Docker Hub repository.** Open <https://hub.docker.com/>, switch to the **hybridcloudworks**
   organisation, and choose **Create repository**.
   - Name: `img-cc-appliance-app`
   - Description: `Cloud Crawler appliance image, published by HCW-CloudCrawler_App.`
   - Visibility: **Public**

   It worked when <https://hub.docker.com/r/hybridcloudworks/img-cc-appliance-app> opens and shows an empty
   repository. If the name is refused as taken, stop: do not pick another name, because the workflow and the
   deployment code both use this one.

2. **Create the OIDC connection.** Open <https://app.docker.com/>, choose the **hybridcloudworks** organisation,
   then **Identity & auth**, **OIDC connections**, **Create OIDC connection**.
   - Provider: **GitHub Actions**
   - Name: `cnt-cc-appliance-app`
   - Add one ruleset (on a connection that already exists, the **Edit** button opens the same screen):
     - Name: `rule-cc-release`
     - Subject claim: `repo:saulpatinojr@34853639/HCW-CloudCrawler_App@1427952504:ref:refs/tags/v*`
     - **Read public repositories**: tick this box. The job pulls the image it has just pushed back by its checksum
       to prove and scan it, and that needs read access. After saving, the box shows as a row `*/*/public` with
       the scope `SCOPE-IMAGE-PULL`.
     - **Repository**: open the pull-down and select `hybridcloudworks/img-cc-appliance-app` (it is listed because
       you created it in step 1). In the **Scopes** pull-down beside it, choose `SCOPE-IMAGE-PUSH` and nothing else.
     - Do not use **Add repository**: this connection is for one repository.
     - **Docker Build Cloud**, Scopes: leave empty.
   - Add **no** ruleset for `main`: nothing on `main` logs in.

   The two numbers in the subject claim are GitHub's own ids for your account and for this repository, so renaming
   either never breaks the rule; they are public, not secrets. **What the rule trusts:** any workflow in this
   repository that runs for a tag starting with `v`, not only `publish-images.yml`. What limits who can create such
   a tag is the repository's "Protect release tags" ruleset (see "Branch and tag protection"), so keep that ruleset
   in place. It worked when the connection is listed and shows a **connection id** (a long code in five groups
   separated by hyphens) and the ruleset shows two rows: `*/*/public` with `SCOPE-IMAGE-PULL`, and
   `hybridcloudworks/img-cc-appliance-app` with `SCOPE-IMAGE-PUSH`. Copy the connection id for the next step. It is
   an identifier, not a secret.

3. **Store the connection id on the repository.** PowerShell; the line asks for the id, so nothing is retyped:

   ```powershell
   $conn = Read-Host "Docker Hub OIDC connection id"; gh variable set DOCKERHUB_CONNECTION --body $conn --repo saulpatinojr/HCW-CloudCrawler_App
   ```

   It worked when this line lists `DOCKERHUB_CONNECTION` (PowerShell or bash):

   ```powershell
   gh variable list --repo saulpatinojr/HCW-CloudCrawler_App
   ```

   If it is missing, run the first line again. If `gh` says you are not signed in, run `gh auth login` first.

4. **Run the dry run.** PowerShell or bash:

   ```powershell
   gh workflow run publish-images.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main
   ```

   Open [the workflow's Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/publish-images.yml)
   and wait for the newest run. It worked when the `dry-run` job is green, the `publish` job is shown as skipped,
   and the run's summary says "Nothing was pushed, tagged or signed, and there was no Docker Hub login." If it is
   red, do not go on: open the failed step, and fix `main` in a pull request (a red scan step means the base image
   needs updating; see "Image scan and accepted risk"). This is the first time the workflow runs anywhere, so a
   failure here is possible and costs nothing.

5. **Switch publishing on.** Before you run this, know that it **cannot be undone for a version once its tag is
   pushed**: from then on every version tag publishes an image that anyone can pull. PowerShell or bash:

   ```powershell
   gh variable set DOCKERHUB_ENABLED --body true --repo saulpatinojr/HCW-CloudCrawler_App
   ```

   It worked when `gh variable list --repo saulpatinojr/HCW-CloudCrawler_App` shows `DOCKERHUB_ENABLED` with the
   value `true`. To switch publishing off again before any tag, set it to `false` with the same command.

6. **Release.** Follow "Release steps" under "Releasing the engine" above; nothing about the tag changes. Step 2
   there now includes the image's dry run, and step 3's check refuses the tag unless that dry run was green on the
   commit you are tagging. The tag is pushed by you.

7. **Check the result.** On [the workflow's Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/publish-images.yml)
   the run for the tag is green and its summary has a heading "Published image" with one line of the form
   `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:` followed by 64 characters. That whole line is the value
   the deployment needs ([Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/)). The summary also prints a `cosign verify`
   command; pasted into a window that has [cosign](https://docs.sigstore.dev/cosign/system_config/installation/) 3
   or later, it ends with a list of checks that were made, and an error means the image is not the one this
   workflow signed. **Not run:** no image exists yet, so that command has never been tried.

### If the image release goes wrong

| What happened | What the public sees | What to do |
| --- | --- | --- |
| The `publish` job was skipped | Nothing | `DOCKERHUB_ENABLED` is not `true`, or the run was a manual one. That is the designed behaviour. |
| It failed at "DOCKERHUB_CONNECTION holds a connection id" | Nothing | Do step 3 again, then **Re-run failed jobs** on the run. |
| It failed at the version check | Nothing | The tag and the versions disagree. The engine release fails the same way; see "If a release goes wrong" above. |
| It failed at the login | Nothing | The connection or its ruleset does not match step 2 (most often the subject claim). Correct it in Docker, then **Re-run failed jobs**. |
| It failed at "This version is not already published", saying the version is already published | The published image, unchanged | Nothing. This is a re-run of a release whose image is already out, and the job is built to refuse it. Do not try again. |
| It failed at "This version is not already published", saying it could not tell | Nothing new | Docker Hub did not give a clear answer. Nothing was built or pushed. **Re-run failed jobs**. |
| It failed at a proof or at the scan | No version tag and no signature. An image with no version tag is left on Docker Hub | Remove the leftover (steps below). Fix `main` in a pull request and release the next version. |
| It failed at signing or verifying | No version tag. An image with no version tag is left on Docker Hub, and perhaps its signature | If the cause looks temporary (Sigstore or Docker did not answer), **Re-run failed jobs** once, knowing what that does: it builds a **new** image with a new checksum, and the earlier one and its signature stay on Docker Hub, so remove them afterwards (steps below). Otherwise remove the leftover, fix `main`, and release the next version. |
| It failed at the tag step, and the tag `v<version>` does not exist on Docker Hub | No version tag. A signed image with no version tag is left on Docker Hub | **Re-run failed jobs** once. It builds a **new** image, so remove the earlier one and its signature afterwards (steps below). |
| It failed at the tag step, and the tag `v<version>` exists on Docker Hub (only `sha-<commit>` is missing) | The version is published | **Do not re-run**: the job would be refused, and nothing needs repair. The version tag and the checksum are what deployments use; the `sha-<commit>` tag is a convenience for finding the commit and can stay missing. |

To see which of the last two rows applies, open
<https://hub.docker.com/r/hybridcloudworks/img-cc-appliance-app/tags> and look for the tag `v` followed by the
version.

**What a re-run does.** **Re-run failed jobs** runs the workflow file as it is in the tagged commit, so it helps
only when the cause was outside the repository. It also **builds the image again**, and the second build is a
different image with a different checksum, because every build picks up the Debian security updates of that moment.
So a re-run never repeats the first attempt: it makes a new image and leaves the first one, and its signature if it
got that far, on Docker Hub for you to remove. And a published version never changes: before it builds anything,
the job asks Docker Hub whether the tag `v<version>` already exists, and stops if it does (or if it cannot get a
clear answer). A mistake in the workflow or a script cannot be repaired for that tag: that version has no image, the
engine wheel is unaffected, and the next version carries the fix.

**Removing an image that was pushed but never tagged.** When a proof, the scan or the signing fails after the
push, the image is on Docker Hub under its digest with no tag pointing at it. Nothing uses it and no deployment
can name it by a tag, but it stays until someone removes it.

1. Find the digest. Open the failed run on
   [the workflow's Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/publish-images.yml),
   open the step "Pull that exact digest back into the runner's own Docker", and copy the `sha256:` value it
   printed.
2. Open the repository's Tags page, <https://hub.docker.com/r/hybridcloudworks/img-cc-appliance-app/tags>, signed
   in as an owner of the **hybridcloudworks** organisation.
3. Look for an entry with that digest. An image without a tag may be shown as untagged or may not be listed on
   this page at all; if you cannot see it, open **Image Management** for the repository (on the repository's own
   page in Docker Hub) and look under images and manifests for the same digest. Entries whose name starts
   `sha256-` belong to cosign: they are the signature of an image, and one with the same characters as your digest
   goes with it.
4. **This deletes, and cannot be undone.** Select only the entries with the digest from step 1, and delete them.
   Do not delete an entry that has a `v` or `sha-` tag: that is a published release.
5. It worked when the digest no longer appears. If you are unsure which entry is which, leave it: an image with no
   tag harms nothing, and asking first costs less than deleting a release.

Where exactly Docker Hub lists an image that has no tag was **not checked** from the session that wrote this; steps
3 and 4 name both places it can be.

## Repository layout

```text
packages/cloud-crawler-core/   the engine: models, normalise, detectors, drift, ledger, redaction, hashing
src/cloud_crawler_appliance/   the appliance application: edition guard, config, logging, Entra sign-in, MCP server, HTTP API,
                               and mcp_host/ (the client of Azure MCP Server: contract, stdio and recorded hosts, collection)
tests/                         unit, security, contract (Azure MCP 3.0.0 snapshot) and acceptance suites
samples/                       fictional Resource Graph exports, decisions and recorded Azure MCP results
                               (subscription 00000000-0000-0000-0000-000000000001)
infrastructure/docker/         the hardened Dockerfile, the pinned base image and the pinned Azure MCP Server image
infrastructure/terraform/      appliance-azure: the deployment code for Azure Container Apps and cleanup.ps1, which removes it
scripts/                       the lockfile check, the release version guard, the pre-tag check, the release publisher, the release wheel verifier, the image scan,
                               the image proofs, the image signing and verifying scripts and the documentation governance check
.github/workflows/             ci, security, image-scan, codeql, dependency-review, publish-core (the engine release),
                               publish-images (the image release), repository-admin
```

There is no `docs/` folder: the guide pages and this edition's decision records are on the
[HCW documentation site](https://docs.hybridcloudworks.com/apps/cloud-crawler/).

## Rules that do not bend

- No secrets, tokens, customer inventories or real tenant, subscription or
  resource identifiers anywhere, fixtures and tests included. Samples use
  subscription `00000000-0000-0000-0000-000000000001` and `hcw-sample-*`
  names only.
- The engine depends on pydantic only: no HTTP client, no cloud SDK. It moves
  downstream to the AddOn unchanged (ADR 0002).
- Verdicts come from detectors, never from a model. Unknown lowers coverage,
  never score. Detector ids are only ever added, never renamed.
- The appliance refuses to start when a secret-bearing credential variable is
  present (`AZURE_CLIENT_SECRET`, `AZURE_CLIENT_CERTIFICATE_PATH`,
  `AZURE_CLIENT_CERTIFICATE_PASSWORD`,
  `AZURE_USERNAME`, `AZURE_PASSWORD`).
- Logs are content-free: counts, durations, flags and hashed identifiers. A rejected token is logged as a status and
  a fixed reason word, never the token, a claim or an identifier.
- With Entra sign-in on, the actor of a human-only tool is the validated token's object id, never a typed value, and
  an app-only token cannot call those tools (ADR 0004).
- Azure MCP Server stays at 3.0.0 until an ADR records the upgrade criteria
  being met (ADR 0001).

## Branch and tag protection

Two GitHub rulesets protect this repository. They are applied by the owner-approved `repository-admin` workflow
(tasks `protect-main` and `protect-release-tags`) and can be checked under Settings, Rules, Rulesets:

- **Protect main:** `main` cannot be deleted or force-pushed, changes arrive through a pull request, and the seven
  checks `lint`, `test`, `contract`, `pip-audit`, `secret-scan`, `image` and `terraform` must pass. **`terraform`
  was added to the list in the repository on 2026-12-18 and is not yet in the live ruleset:** until you do the steps
  below, the `terraform` check runs on every pull request but GitHub does not require it.
- **Protect release tags:** a `v*` tag cannot be moved or deleted once pushed. This is a repository rule that the owner
  could lift, not a law of GitHub (see "Last resort: lifting the tag rule" under "Releasing the engine"). Check the
  version before tagging.

**Making `terraform` a required check (once, after the pull request that added it is merged).** The ruleset on
GitHub is only changed by the `repository-admin` workflow, and every run of it waits for your approval. Do this
after the pull request is merged and after any other open pull request has been brought up to date with `main`: a
pull request whose branch is older than the `terraform` job cannot report that check, and once the check is required
GitHub would hold such a pull request until its branch is updated.

1. See what would change, without changing anything. PowerShell or bash:

   ```powershell
   gh workflow run repository-admin.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main -f task=protect-main
   ```

2. Open [the workflow's Actions page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/repository-admin.yml),
   open the newest run, choose **Review deployments**, tick `admin-ops`, and choose **Approve and deploy**. It worked
   when the run is green and its log has the line "The update removes and weakens nothing that is live." and, under
   "The update would ADD or CHANGE these (not weaker):", the required check `terraform` and nothing else. If it lists
   anything else, stop and ask before going on.
3. Make the change. This alters the rules of `main`; it can be reversed by running the workflow again from a commit
   whose list does not have the check, with "allow weakening" ticked. PowerShell or bash:

   ```powershell
   gh workflow run repository-admin.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main -f task=protect-main -f apply=true
   ```

4. Approve that run the same way as in step 2. It worked when the run is green and
   [the ruleset page](https://github.com/saulpatinojr/HCW-CloudCrawler_App/settings/rules) shows `terraform` among
   the required status checks of "Protect main". If the run is red, nothing was changed; read its last lines.

## Image scan and accepted risk

The appliance image is built on a Debian base image, and Debian packages sometimes carry a known vulnerability that has no
fixed version yet. So that the same findings do not keep resurfacing without anyone deciding about them, the workflow
`.github/workflows/image-scan.yml` builds the image and scans it with Trivy every Monday at 05:37 UTC, on **Run workflow**,
and on a pull request that changes `infrastructure/docker/`, `requirements.lock.txt` or the scan files. It is not one of
the required checks: a vulnerability published tomorrow must not block an unrelated pull request.

- **It fails** (red run) on a HIGH or CRITICAL vulnerability that has a fix available and that `.trivyignore.yaml` does
  not accept. The answer is to update the base image (see `infrastructure/README.md`).
- **It warns** about a HIGH or CRITICAL vulnerability that has no fix and is not in `.trivyignore.yaml`. The answer is a
  decision by the owner: add an entry, or act.
- **`.trivyignore.yaml` is the accepted-risk file.** Each entry has an id, a reason, an owner and an expiry date
  (at most 180 days ahead). When the date passes, Trivy stops hiding the finding and `tests/unit/test_image_scan.py` fails
  until someone reads the entry again, then renews or removes it. Two weeks before that, the weekly
  `.github/workflows/register-expiry.yml` (Mondays 03:41 UTC) opens one issue labelled `image-scan-register` listing
  the entries that are due, so the date does not arrive unannounced. Its header records the first scan (2026-10-25): 164
  findings in the Debian packages, none with a fix; 44 of them HIGH, which are 8 distinct vulnerabilities, all accepted
  for now with a reason; none CRITICAL; nothing in the Python packages.

To run the scan yourself, with Docker running (on Windows, Docker Desktop with the `desktop-linux` context), in bash:

```bash
bash scripts/scan-image.sh
```

It builds the image, scans it in a disposable, locked-down container (read-only file system, no capabilities, no Docker
socket), prints a summary and removes everything it created. Trivy is pinned by digest (a tag alone can be moved; see
[GHSA-69fq-xp46-6x23](https://github.com/advisories/GHSA-69fq-xp46-6x23)). Docs:
[Trivy](https://trivy.dev/latest/docs/), [ignoring findings](https://trivy.dev/latest/docs/configuration/filtering/).

## Where the documentation lives

The owner decided on 2026-12-20 that this repository keeps no wiki and no documentation folder: "the wiki does not
exist anymore and /docs should not [be] documentation". Long-form documentation (guides, runbooks, architecture and
decision records) is on the HCW documentation site,
[docs.hybridcloudworks.com/apps/cloud-crawler](https://docs.hybridcloudworks.com/apps/cloud-crawler/), and is written in
the `docs/apps/cloud-crawler/` folder of the website repository,
[HCW-HybridCloudWorks](https://github.com/saulpatinojr/HCW-HybridCloudWorks). A new decision record is written there
too (copy the [template](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/template/); the next number
is 0009).

This repository keeps only the Markdown that belongs with the code: this README, `CHANGELOG.md`, `VALIDATION.md`,
`CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `CLAUDE.md`, the files GitHub reads from `.github/`, and the short READMEs of
`infrastructure/`, `samples/` and the engine package (the engine's wheel metadata needs its README).
`scripts/check-docs-governance.py` enforces that list and checks that every relative link in those files points at a
file that exists; `tests/unit/test_docs_governance.py` runs it in the `test` job. To run it yourself, in bash or
PowerShell, from the repository root:

```bash
uv run python scripts/check-docs-governance.py
```

You should see `docs governance: no docs/ folder, no Markdown outside the allowed list, every relative link resolves`.

The GitHub Pages site this repository used to build from the same files (`pages.yml`, `scripts/build-pages.py`) was
retired in the same change, so there is one place to read the documentation. Pages is still turned on in the
repository settings, so its last copy stays online until the owner turns it off at
https://github.com/saulpatinojr/HCW-CloudCrawler_App/settings/pages.

## Repository standards

This repository carries `CONTRIBUTING.md` (how a change gets into `main`), `CODE_OF_CONDUCT.md`, `CHANGELOG.md`,
`.github/SECURITY.md`, `.github/CODEOWNERS`, the pull request template and the issue forms (bug report, feature request,
decision record, work item), CodeQL, dependency review, Dependabot and Qlty configuration. Its decision records are on
the [HCW documentation site](https://docs.hybridcloudworks.com/apps/cloud-crawler/decision-log/).
Pull requests open ready for review and follow the pull request template in `.github/`; `CHANGELOG.md` is updated in the same
pull request as the change.

## Contributing, security, license

See `CONTRIBUTING.md`, `.github/SECURITY.md`, [LICENSE](LICENSE) (MIT) and [NOTICE](NOTICE) (the licence, where the
engine is released, what this repository takes from Azure MCP Server, and the trademark statement).
