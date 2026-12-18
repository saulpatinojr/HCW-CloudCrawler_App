# 0008. The App runs hosted on Azure Container Apps beside its own Azure MCP Server 3.0.0, under managed identities

- **Status:** Accepted
- **Date:** 2026-12-18 (proposed and accepted the same day)
- **Owners:** Hybrid Cloud Works owner (saulpatinojr)
- **Issue:** none. The owner decided on 2026-12-18, in a working session, to build the hosted run and an appliance
  image next. This record says how. The owner accepted it as written on 2026-12-18, in a working session, with Azure
  MCP Server's usage telemetry left on.

> **Read this first: can Azure MCP Server 3.0.0 do what this design needs?** Yes, as far as it could be checked
> without Azure. On 2026-12-18 the pinned package `@azure/mcp@3.0.0` was started with `--transport http` on this
> computer's own address and answered over HTTP with the same twelve tools, byte for byte, as the committed contract
> snapshot. It also offers the sign-in mode this design needs (`--outgoing-auth-strategy UseHostingEnvironmentIdentity`,
> which means "use the identity of the place I am running in"). **Three things were not checked, because they need
> Docker or a real Azure subscription, and nothing in this session had either:** the container image itself was never
> run (only the npm build of the same version was), no token was ever requested from a managed identity, and no call
> to Azure was made. The table under "What was checked, and what was not" marks every fact, and "Validation" says how
> the owner's first deployment confirms the rest. If one of those three fails, the nearest design 3.0.0 is already
> proven to support is alternative A below (the App starts the server as a child process inside its own container).
> Nothing here moves off 3.0.0.

## Context

Cloud Crawler asks Azure what exists through **Azure MCP Server**, a separate program published by Microsoft. MCP
(Model Context Protocol) is a standard way for one program to offer "tools" that another program calls. Cloud Crawler
is pinned to version 3.0.0 of that server ([ADR 0001](0001-pin-azure-mcp-server-3-0-0.md)) and never copies it, changes
it or builds it in.

Today the App can only reach Azure on a developer's computer. It starts the server as a child process and talks to it
over **stdio** (the two programs pass messages through the child's input and output, like a pipe). The server signs in
to Azure as the developer, using whatever `az login` left on that computer. A server in a data centre has no developer
signed in, so that model cannot run hosted. The README lists the missing pieces under "Not yet", and this is the only
one of the four Hybrid Cloud Works Apps that has never published a container image (a packaged copy of the program
that a hosting service can run).

On 2026-12-18 the owner decided to build two of those missing pieces next: **the hosted run** (the App reaching a
hosted Azure MCP Server with no person signed in) and **an appliance image** (published so it can be deployed). The
operator pane (screens for a person) and the persistent ledger (a database that survives a restart) are **not** part
of that decision.

Three things constrain the answer:

- **The owner-approved design already drew the picture.** The proposal *Azure Architecture MCP Appliance on Azure MCP
  Server 3.0* (website repository, `docs/architecture/azure-architecture-mcp-appliance.md`, sections 8.6, 10.2 and 18)
  describes two containers in one Azure Container Apps environment (Azure's service for running containers without
  managing servers): the appliance, and its own Azure MCP container that nothing else can reach. This record follows
  that picture and says where it departs from the detail, and why.
- **No stored credential, ever.** The App refuses to start when a variable that carries a secret is present
  ([ADR 0003](0003-the-addon-never-calls-azure.md)). The hosted identity therefore has to be a **managed identity**: an
  identity Azure gives to a running resource, with no password or key that anyone holds or has to renew.
- **The contract must not move.** Whatever transport is used, the tools the App may call are the twelve in
  `tests/contract/snapshots/azmcp-3.0.0-tools.json`.

### What was checked, and what was not

Every fact this design leans on, with how it was checked on 2026-12-18. "Run" means the pinned npm package was started
on this computer's own address (`127.0.0.1`), sent `initialize` or `tools/list` only, and stopped; no Azure sign-in
and no Azure call. "Tag source" means the file as it is at the upstream tag `Azure.Mcp.Server-3.0.0`.

| # | Fact | Status | How |
| --- | --- | --- | --- |
| 1 | The pin resolves: `@azure/mcp@3.0.0` reports `3.0.0+6369a8a7a9822e804f4986f67619dfcd28fc815b` | Verified | `npx -y @azure/mcp@3.0.0 --version` (Node.js 24.22.3); the same build id ADR 0001 records |
| 2 | `server start` has `--transport`, default `stdio` | Verified | `npx -y @azure/mcp@3.0.0 server start --help` |
| 3 | `--transport http` works in 3.0.0: the server listens with Kestrel on the address in `ASPNETCORE_URLS` and serves MCP streamable HTTP as `POST /` | Verified on the npm build | Run: `initialize` answered `serverInfo.version` `3.0.0`; the server log names the endpoint `MCP Streamable HTTP \| HTTP: POST /` |
| 4 | Over HTTP the server is stateless: `tools/list` is answered without a prior `initialize`, and no session header is returned | Verified on the npm build | Run |
| 5 | The tool list over HTTP equals the contract snapshot: twelve tools, identical names, input schemas and output schemas, with and without `--disable-proxy-tools` | Verified on the npm build | Run, compared with `tests/contract/snapshots/azmcp-3.0.0-tools.json` |
| 6 | With incoming sign-in left on (the default), a request without a token gets `401` and a `WWW-Authenticate: Bearer` header; `GET /health` answers `200 Healthy` without a token; `/.well-known/oauth-protected-resource` names the scope `<client id>/Mcp.Tools.ReadWrite` | Verified on the npm build | Run with placeholder `AzureAd__TenantId` and `AzureAd__ClientId` values |
| 7 | With incoming sign-in switched off (`--dangerously-disable-http-incoming-auth`), `GET /health` answers `404` | Verified on the npm build | Run. This differs from the proposal's section 5.3, which reads as if `/health` always exists |
| 8 | The server binds every address (`http://0.0.0.0:<port>`) without an extra switch | Verified on the npm build | Run. The proposal (section 18.2) asked for this to be checked for 3.0 |
| 9 | An application (no person) is accepted when its token carries the role `Mcp.Tools.ReadWrite.All`; a person's token needs the scope `Mcp.Tools.ReadWrite` | Documented, not exercised | Tag source [`docs/Authentication.md`](https://github.com/microsoft/mcp/blob/Azure.Mcp.Server-3.0.0/docs/Authentication.md), "Inbound Authentication"; Microsoft Learn, [Deploy a self-hosted remote Azure MCP Server and connect to it using Microsoft Foundry](https://learn.microsoft.com/azure/developer/azure-mcp-server/how-to/deploy-remote-mcp-server-microsoft-foundry). No Entra directory was used |
| 10 | `--outgoing-auth-strategy` takes `NotSet`, `UseHostingEnvironmentIdentity` and `UseOnBehalfOf`; the on-behalf-of value is valid only with HTTP and incoming sign-in on; an application token cannot be exchanged on behalf of anyone | Verified (the option and its values); documented (the rules) | `server start --help`; tag source [`azmcp-commands.md`](https://github.com/microsoft/mcp/blob/Azure.Mcp.Server-3.0.0/servers/Azure.Mcp.Server/docs/azmcp-commands.md) and `docs/Authentication.md`, "Supported Authentication Combinations" |
| 11 | A user-assigned managed identity is chosen by setting `AZURE_CLIENT_ID` to its client id | Documented, not exercised | Tag source `docs/Authentication.md`, "RBAC". No managed identity existed in the session, so no token was requested |
| 12 | `AZURE_TOKEN_CREDENTIALS=managedidentitycredential` restricts the server to the managed identity | Partly verified | The server starts with that value (run). Microsoft's sample sets it ([`azmcp-foundry-aca-mi`, `infra/modules/aca-infrastructure.bicep`](https://github.com/Azure-Samples/azmcp-foundry-aca-mi/blob/main/infra/modules/aca-infrastructure.bicep), read on its `main` branch, which is not pinned to 3.0.0). The sign-in itself was not exercised |
| 13 | The container image exists as `mcr.microsoft.com/azure-sdk/azure-mcp:3.0.0`, index digest `sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa`; the other path ADR 0001 mentions, `mcr.microsoft.com/azure-mcp`, does not exist | Verified | The registry's own answers: the tag list holds `3.0.0`, the manifest request returned that digest, and the other path returned `404`. This settles the open question in ADR 0001, decision 1 |
| 14 | The image's start command is fixed (`ENTRYPOINT ["./server-binary", "server", "start"]`), it runs as a non-root user, and it is built on Alpine Linux | Read, not run | Tag source [`Dockerfile`](https://github.com/microsoft/mcp/blob/Azure.Mcp.Server-3.0.0/Dockerfile). Docker was installed here but its service was not running, so the image was never started |
| 15 | HTTP transport is available in the container image | Documented, not run | Tag source `azmcp-commands.md`: "`http` (supported only in the Docker image distribution and other builds with HTTP enabled)". Facts 3 to 8 show the npm build has it too |
| 16 | How the flags reach the container | **Conflicting, not observed** | The tag source `azmcp-commands.md` says to leave the command empty and to build your own image "if you need to ... add extra arguments". Microsoft's own sample (fact 12) leaves the command empty and passes the flags as container arguments (`args`), with no image of its own. Decision 1 picks the sample's way and names the fallback |
| 17 | The server sends usage telemetry to Microsoft unless `AZURE_MCP_COLLECT_TELEMETRY=false` is set | Documented, not confirmed | Tag source `servers/Azure.Mcp.Server/README.md`. While the test servers ran, the session's network refused connections to `*.in.applicationinsights.azure.com`, but another Azure MCP process was running in the same session, so those attempts cannot be pinned on the test servers, and the switch's effect was not confirmed |
| 18 | With incoming sign-in on, the server writes ASP.NET data-protection key files under the user's home folder at start | Observed | Run (the files were removed afterwards). It matters for a read-only file system |
| 19 | An app with **internal** ingress is reachable only from other apps in the same Container Apps environment; an HTTP request through ingress may take at most 240 seconds | Documented | Microsoft Learn, [Ingress in Azure Container Apps](https://learn.microsoft.com/azure/container-apps/ingress-overview) |
| 20 | Inside a container app, a managed identity token is requested with a plain HTTP `GET` to the address in `IDENTITY_ENDPOINT`, with the header `X-IDENTITY-HEADER` and the parameters `resource`, `api-version=2019-08-01` and `client_id` | Documented, not exercised | Microsoft Learn, [Managed identities in Azure Container Apps](https://learn.microsoft.com/azure/container-apps/managed-identity), "REST endpoint reference" |
| 21 | The built-in role **Reader** grants `*/read` on the control plane and nothing else | Documented | Microsoft Learn, [Azure built-in roles for General](https://learn.microsoft.com/azure/role-based-access-control/built-in-roles/general) |
| 22 | The exact permissions each of the four tools in the standard sequence needs | **Not verified** | Reader is assumed to be enough because all four are read-only listings; a narrower custom role was not derived. See decision 2 |

The Microsoft Learn documentation tools were available in this session and every Learn page above was opened with
them on 2026-12-18. The GitHub files were fetched the same day.

## Decision

### 1. Topology: two container apps in one environment

1. **Two container apps, one Container Apps environment.** `ca-cc-appliance` runs this repository's image.
   `ca-cc-azmcp` runs Microsoft's Azure MCP Server image, unchanged. A sidecar (both containers inside one app) was
   considered and not chosen; see alternative B. The reasons for two apps:
   - **Each app gets its own identity.** In Container Apps a managed identity is attached to an app, and every main
     container of that app can ask for its tokens. With one app, the appliance container could ask for a token that
     reads the subscription directly. With two apps, the only thing the appliance can do is call the tools the Azure
     MCP app offers.
   - **Incoming sign-in on Azure MCP stays on.** Nothing in this design uses a switch whose name starts with
     `--dangerously`.
   - **It is the picture the owner approved** (proposal section 10.2), and it is the shape Microsoft publishes samples
     for (fact 9).
   - **It is the starting point for on-behalf-of later.** That flow needs HTTP with incoming sign-in on (fact 10), so
     the later change is a different value for one flag and some settings, not a new topology.
2. **The Azure MCP image is Microsoft's own, pinned by digest, and never rebuilt here:**
   `mcr.microsoft.com/azure-sdk/azure-mcp@sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa`
   (the index digest of the tag `3.0.0`, fact 13). The follow-up pull request records it in
   `infrastructure/docker/versions.env` as `AZURE_MCP_IMAGE` and `AZURE_MCP_IMAGE_DIGEST`, as ADR 0001 asks. The App
   never links, forks, vendors or embeds the server.
3. **The flags are passed as container arguments; the command stays empty**, the way Microsoft's sample does (fact
   16). This departs from the proposal's section 18.2, which planned a derived image with the flags baked in. The
   reason: a derived image would be a second image to build, scan and publish, on an Alpine base, and the owner's rule
   for images this estate builds is Debian 13 only. Using Microsoft's image as it is keeps that rule and keeps "never
   rebuilt here" literally true. **Fallback, if the first deployment shows the arguments are not honoured:** the
   derived image of proposal section 18.2, recorded as an amendment to this record.
4. **The arguments**, in this order:
   `--transport http --outgoing-auth-strategy UseHostingEnvironmentIdentity --read-only --mode all
   --structured-output-mode compact --disable-proxy-tools`, then `--namespace` once for each of `advisor`, `pricing`,
   `policy`, `group`, `subscription`, `wellarchitectedframework` and `cloudarchitect`. The namespaces and the mode are
   the ones `mcp_host/contract.py` already holds, so the list is written once and the deployment code reads it from a
   test, not from memory. Never passed: `--dangerously-disable-http-incoming-auth`,
   `--dangerously-disable-elicitation`, `--dangerously-disable-ssrf-protections-by-namespace`.
5. **Ingress.** `ca-cc-azmcp` has internal ingress on port 8080: only apps in the same environment can reach it (fact
   19), and the environment holds these two apps and nothing else. `ca-cc-appliance` also has internal ingress in this
   record, because there is no operator pane yet and no caller outside the environment. Publishing the appliance to a
   network or to the internet is a later decision with its own record; the deployment code carries the switch, off by
   default, and refuses to plan an external appliance without sign-in.
6. **One replica each, always on** (`min_replicas = 1`, `max_replicas = 1`). The appliance's ledger lives in memory, so
   a second copy would have a different ledger and a stop would empty it. The Azure MCP app could scale to zero, but
   then the first call of a run would meet a server that is still starting.

### 2. Identity: two user-assigned managed identities, no stored credential

1. **`id-cc-azmcp` is attached to `ca-cc-azmcp` only.** It is the identity that reads Azure. The container gets
   `AZURE_CLIENT_ID` (its client id, which is an identifier, not a secret) and
   `AZURE_TOKEN_CREDENTIALS=managedidentitycredential`, and the flag `UseHostingEnvironmentIdentity` tells the server
   to use it for every call to Azure (facts 10 to 12).
2. **`id-cc-appliance` is attached to `ca-cc-appliance` only.** It has **no Azure role at all**. Its one permission
   is the application role `Mcp.Tools.ReadWrite.All` on the Azure MCP server's app registration (decision 2.4), which
   lets it call the Azure MCP app and nothing else. The name says "ReadWrite", but the server runs with `--read-only`,
   so no writing tool exists to call.
3. **Azure roles, the minimum for the standard sequence.** The standard sequence is the README's four read-only
   steps: `subscription_list`, `group_list`, `advisor_recommendation_list` (twice) and `policy_assignment_list`.
   `id-cc-azmcp` gets the built-in role **Reader** on each subscription the owner lists, and nothing else: no
   Contributor, no data-plane role, no Cost Management Reader (the cost collector is not part of this record). Reader
   is `*/read` on the control plane (fact 21), which covers subscriptions, resource groups, Advisor recommendations and
   policy assignments. **Not verified:** that these four tools need nothing more (fact 22). A custom role holding only
   the four read actions would be narrower still; it is left for later, because the tools on the allow-list beyond the
   standard sequence would each need their action added and a missing one fails only at run time.
4. **How the App authenticates to Azure MCP.** The owner's directory gets one app registration for the Azure MCP
   server, with the application role `Mcp.Tools.ReadWrite.All` and **no password and no certificate**. The role is
   assigned to `id-cc-appliance`. The Azure MCP container is told about it with three settings that are not secrets:
   `AzureAd__Instance` (the Microsoft sign-in address), `AzureAd__TenantId` and `AzureAd__ClientId`. Before a run, the
   appliance asks its own identity endpoint for a token whose audience is that app registration (`api://` followed by
   its client id), with a plain HTTP request and no Azure SDK (fact 20), and sends it as `Authorization: Bearer` on
   each call. The token is for the Azure MCP app only. It is useless against Azure Resource Manager, it lives in
   memory until shortly before it expires, and it is never written to a log, a file, the ledger or a response.
5. **Why the start-up refusals still allow this.** `edition.py` refuses `AZURE_CLIENT_SECRET`,
   `AZURE_CLIENT_CERTIFICATE_PATH`, `AZURE_CLIENT_CERTIFICATE_PASSWORD`, `AZURE_USERNAME` and `AZURE_PASSWORD`, because
   each one carries a secret or names where one is. A managed identity needs none of them: Azure hands the container
   `IDENTITY_ENDPOINT` and `IDENTITY_HEADER`, and the client id is an identifier. The list of refused variables does
   not change. The appliance container is given **no** `AZURE_*` variable at all; its identity's client id arrives as
   `CC_AZMCP_IDENTITY_CLIENT_ID`.
6. **The appliance's own callers** are a separate matter and already decided: the image listens on every address, so
   the appliance refuses to start unless `CC_AUTH_MODE=entra` is set, with its own tenant and audience
   ([ADR 0004](0004-entra-token-validation-on-api-and-mcp.md)). That is a second app registration, for the appliance's
   API. The two are kept apart: a token for the appliance is not accepted by Azure MCP, and the reverse.
7. **Deferred, on purpose: on-behalf-of.** Forwarding a signed-in person's token through Azure MCP's on-behalf-of
   flow, so that Azure sees the person and applies their own permissions, is **out of this record**. It needs a
   person's token to arrive at the appliance, a client application for that person to sign in to, a credential on the
   server app that is federated to a managed identity, and consent in the directory; none of that can be tested until
   the hosted run exists; and the standard sequence runs with no person present. It gets its own record once this one
   is deployed. Until then every hosted observation is made as one shared identity, and its provenance says
   `managed-identity`.

### 3. The App's side

1. **A fourth host mode.** `CC_AZMCP_MODE` gains the value `http` beside `off`, `stdio` and `recorded`. The default
   stays `off`, and `stdio` stays the development model for a developer's own computer; neither changes. The image
   cannot run `stdio` (it carries no Node.js), so in the image the useful values are `off`, `recorded` and `http`.
2. **Settings, all with the `CC_` prefix, all in `config.py` and `.env.example`, none of them a secret:**

   | Setting | Needed when | Meaning and limits |
   | --- | --- | --- |
   | `CC_AZMCP_URL` | `http` | The Azure MCP app's address. `https://` is required unless the host is `127.0.0.1` or `localhost` (a local test). No user name, query or fragment. |
   | `CC_AZMCP_AUTH` | optional | `managed-identity` (the default with `http`) or `none`. `none` is accepted only when the address is this computer's own, for testing against a local server; anything else refuses to start. |
   | `CC_AZMCP_AUDIENCE` | `managed-identity` | The audience of the token: `api://` and the server app's client id. |
   | `CC_AZMCP_IDENTITY_CLIENT_ID` | `managed-identity` | The client id of `id-cc-appliance`. A GUID. |
   | `CC_AZMCP_CONNECT_TIMEOUT_SECONDS` | optional | Default 5, from 1 to 30. |
   | `CC_AZMCP_READ_TIMEOUT_SECONDS` | optional | Default 180 (what the stdio host uses today), from 10 to 230, under the 240 seconds ingress allows (fact 19). |

   Any `CC_AZMCP_URL`, `_AUTH`, `_AUDIENCE` or `_IDENTITY_CLIENT_ID` present while the mode is not `http` is refused
   at start, as stray Entra settings are today, so a half-finished setup cannot look connected.
3. **A new host class beside the two that exist**, `HttpAzureMcpHost` in `mcp_host/host.py`, behind the same
   `AzureMcpHost` interface and returning the same `ToolResult`. It refuses a tool that is not on the allow-list before
   any request, checks at open that `serverInfo.version` starts with `3.0.0` and refuses otherwise, and reports
   `IdentityMode.MANAGED_IDENTITY`. The engine already has that value, so **the engine does not change**.
4. **Retries.** A tool call that reached the server is never repeated: its result or its failure is what the run
   records, as today. Two things are tried once more, and only once: opening the connection, after one second, when
   nothing answered at all (a replica that is restarting); and a call answered `401`, after asking for a fresh token.
5. **When the server cannot be reached, the App says so and invents nothing.** A failure becomes a `HostError` with a
   fixed code: `server_unreachable`, `server_timeout`, `server_auth` (Azure MCP refused the token),
   `identity_unavailable` (the identity endpoint gave no token) or `server_version`. When the connection cannot be
   opened, `collection_run_azure` answers an error carrying the code, writes no evidence and creates no finding. When
   one tool fails in the middle of a run, the run records that tool's code and goes on, as the standard sequence does
   today. An observation that was not made is never filled in from an earlier one: detectors that needed it answer
   `unknown`, which lowers coverage and never the score.
6. **`/api/health` stays flat and stays honest.** `azureConnectivity` reports the configured mode,
   `http-managed-identity`; it is a statement of configuration, not a live check, and the health route still calls
   nothing. `id`, `version` and `edition` stay at the top level.
7. **The rules that already hold keep holding, because the new host changes only how a result arrives:**
   - *Content-free logs.* Every event still goes through `assert_no_visitor_data`. The new events carry a code, a
     count and a duration, and never the address, the audience, a token, a tool's arguments or a result.
   - *Redaction at ingest, and the raw hash before it.* Both happen in `evidence_from_result` and the engine's
     `ingest`, which every host shares. The HTTP host hands over the same `ToolResult`, so the order is untouched.
   - *`meta.callsAzure`.* `collection_run_azure` stays the only tool that says `true`, and it exists only when a
     host is configured. No other tool's metadata changes.
   - *The contract snapshot.* The existing test stays as it is (stdio, through `npx`). A second test starts the same
     pinned package with `--transport http` on `127.0.0.1` and compares its `tools/list` with the **same** snapshot
     file (fact 5 shows they are equal today). It sends `initialize` and `tools/list` only, with no Azure sign-in. The
     snapshot is still regenerated only with `CC_UPDATE_SNAPSHOT=1`, locally.
   - *No cloud SDK.* The token request is one HTTP `GET` made with the HTTP client the MCP library already brings.
     The image's check that `azure`, `msal` and `boto3` cannot be imported stays, and the workflow's search for a
     client-secret credential class stays.

### 4. The image

1. **It is the image the repository already builds**, `infrastructure/docker/Dockerfile`, and its shape does not
   change: `python:3.15.3-slim-trixie` pinned by digest (Debian 13, the estate's floor; no Alpine), Debian's security
   upgrade applied, packages installed with `pip install --require-hashes` from `requirements.lock.txt` (the export of
   `uv.lock`), the engine and the appliance copied in as source, pip removed, user `10001`, `/tmp` the only path it
   writes to.
2. **In the image:** CPython, the locked runtime packages, `cloud_crawler_core`, `cloud_crawler_appliance`. **Not in
   the image:** Node.js and `npx`, Azure MCP Server, any cloud SDK, pip or any build tool, the samples and recordings,
   the tests, and any setting that names a tenant, a subscription or an address.
3. **Read-only root file system.** The publish workflow proves the image starts and answers `/api/health` when run
   with `--read-only` and a temporary `/tmp`. Whether Container Apps can enforce a read-only root was not checked;
   the deployment code sets it where the provider offers it and says so where it does not.
4. **Health.** Container Apps ignores the Dockerfile's `HEALTHCHECK`, so the deployment code probes
   `GET /api/health` on port 8080 for the appliance (flat: `id`, `version`, `edition`) and `GET /health` on port 8080
   for Azure MCP (fact 6).

### 5. Publishing

1. **The name is `docker.io/hybridcloudworks/img-cc-appliance-app`**, by the owner's convention
   `img-<mo|ca|ne|cc>-<lab-addon|appliance-app>`. The repository is public, so it is pulled without a credential.
2. **One new workflow, `publish-images.yml`**, on the same tags that already release the engine
   (`v[0-9]+.[0-9]+.[0-9]+`) and on **Run workflow**. One tag therefore releases the wheel and the image together,
   under the same version check (`scripts/check-release-version.py`) and the same tag protection.
3. **A manual run is a dry run.** It builds the image, runs the start-up proofs (refused under `AZURE_CLIENT_SECRET`,
   refused without sign-in, user `10001`, no pip, no cloud SDK, read-only start) and the Trivy scan, and stops. That
   job has `contents: read` only: no login, no push, no signature.
4. **Only a tag publishes**, in a second job that is the only one with `id-token: write`. It logs in to Docker Hub
   through the **OIDC connection** (GitHub proves which repository, workflow and tag is asking, and Docker hands back
   a token that lasts fifteen minutes; no password or access token is stored anywhere). It pushes the build **by
   digest with no tag**, scans that exact digest, signs it, and only then gives it the tags `v<version>` and
   `sha-<commit>`. A failed scan leaves no tag and no signature.
5. **Signing is cosign, keyless.** cosign asks Sigstore for a short-lived certificate that names this workflow and
   tag, signs the digest and records the signature in a public log; no key exists to keep or lose. The build's
   provenance (a signed statement of which workflow and commit built it) is attached the same way. The workflow
   verifies the signature before it adds the tags, and the release notes print the digest and the command to verify
   it. Deployments pull by digest, never by tag.
6. **Which sibling to follow.** *Cloud Assessor App* is the base: it is the same kind of repository (Python, `uv`,
   `infrastructure/docker`, the same release guard, the engine and the image released by one tag). Two things are
   taken from elsewhere. From *MigrateOrchestrator App*, the split into a dry-run job with no permissions and a tag job,
   and the order push by digest, scan, then tag; Cloud Assessor scans a local build and then builds again to push, so
   the scanned bytes are not provably the published ones. From *NetworkEyes App*, cosign signing with verification
   before tagging (`scripts/ci/sign_image.sh` and `verify_signed_digest.sh` there); Cloud Assessor and
   MigrateOrchestrator attach a GitHub attestation and do not sign with cosign.
7. **The owner's steps, once, before the first image release** (the Docker pages were not reachable from the session
   that wrote this, so the clicks are the ones recorded for the sibling repositories and are not re-checked here):
   1. At <https://hub.docker.com/>, in the **hybridcloudworks** organisation, create a **public** repository named
      `img-cc-appliance-app`, description `Cloud Crawler appliance image, published by HCW-CloudCrawler_App.`
   2. At <https://app.docker.com/>, same organisation, open **Identity & auth**, **OIDC connections**, **Create OIDC
      connection**, provider GitHub Actions, name `cnt-cc-appliance-app`. Add one ruleset named `rule-cc-release`:
      subject claim `repo:saulpatinojr@34853639/HCW-CloudCrawler_App@1427952504:ref:refs/tags/v*` (the numbers are
      GitHub's ids for the owner and this repository, so a rename never breaks the rule), resource
      `hybridcloudworks/img-cc-appliance-app`, scope **Image Push** only. Add no ruleset for `main`: nothing on `main`
      logs in. Copy the connection id it shows.
   3. In PowerShell, store the id as a repository variable (it is an identifier, not a secret; the line asks for it so
      nothing is retyped):
      `$conn = Read-Host "Docker Hub OIDC connection id"; gh variable set DOCKERHUB_CONNECTION --body $conn --repo saulpatinojr/HCW-CloudCrawler_App`
      It worked when `gh variable list --repo saulpatinojr/HCW-CloudCrawler_App` shows `DOCKERHUB_CONNECTION`.
   4. Start the dry run: `gh workflow run publish-images.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main`
      (PowerShell or bash). It worked when the run is green and its summary says nothing was pushed.
   5. Switch publishing on: `gh variable set DOCKERHUB_ENABLED --body true --repo saulpatinojr/HCW-CloudCrawler_App`
      (PowerShell or bash). **This cannot be undone for a version once its tag is pushed:** a published image can be
      pulled by anyone at once.
   6. Release as the README's "Releasing the engine" already describes. The tag is pushed by the owner.

### 6. Deployment code

1. **Terraform, in `infrastructure/terraform/appliance-azure/`** (the folder name Cloud Assessor App uses), with the
   `azurerm` provider for Azure and `azuread` for the app registration.
2. **What it creates:** a resource group; a Log Analytics workspace; one Container Apps environment; the two
   identities; a Reader role assignment for `id-cc-azmcp` on each scope in the variable `reader_scopes`; the Azure MCP
   server app registration with its application role, its service principal, and the role's assignment to
   `id-cc-appliance`; and the two container apps of decision 1.
3. **Inputs.** `image_ref` has no default and must end in `@sha256:` and 64 hexadecimal characters, so a tag cannot
   be deployed. `azure_mcp_image_ref` defaults to the digest in decision 1.2. `reader_scopes`, the tenant id and the
   appliance's own sign-in audience (ADR 0004) have no default. Nothing in the folder names a real tenant,
   subscription, region or address; examples use `00000000-0000-0000-0000-000000000001`.
4. **No secret in state.** There is no password or certificate on the app registration, no `secret` block on either
   container app, no registry credential (both images are public), and no output marked sensitive because none holds
   one. What the state does hold is identifiers: client ids, object ids and resource ids.
5. **Validated and planned only.** CI runs `terraform fmt -check`, `terraform validate` and `terraform test` with
   mocked providers, none of which signs in to Azure. **No agent session runs `terraform apply` or calls live Azure**
   (`CLAUDE.md`). The owner reads the plan and applies it. The apply needs, on the owner's own account, the right to
   assign roles on each scope (Owner or User Access Administrator) and the right to create an app registration and
   assign its application role in the directory; which directory role is the smallest that allows the second was not
   verified.

### Implementation notes (2026-12-18)

Four points where the deployment code of the second follow-up fills in or goes further than the wording above. None
changes a decision.

- **The plan always refuses an appliance that is reachable from outside its environment** (decision 1.5). Sign-in is
  always on in the deployment code, so "an external appliance without sign-in" cannot be planned in the first place;
  and publishing the appliance outside is a later decision with its own record. The switch
  (`appliance_external_enabled`) exists, is off, and is refused when set, until that record exists.
- **One deployment variable that is not named above, `azure_mcp_disable_https_redirection`, off by default.** The
  3.0.0 source turns on ASP.NET's HTTPS redirection unless the setting
  `AZURE_MCP_DANGEROUSLY_DISABLE_HTTPS_REDIRECTION` is `true`
  ([`ServerStartCommand.cs` at the tag](https://github.com/microsoft/mcp/blob/Azure.Mcp.Server-3.0.0/core/Microsoft.Mcp.Core/src/Areas/Server/Commands/ServerStartCommand.cs)),
  and Microsoft's Container Apps sample sets it, because the platform ends TLS in front of the container. The run
  recorded as facts 3 and 6 saw no redirect on plain HTTP, so the deployment leaves the setting out. The variable is
  the named fallback if the first deployment shows redirects; using it is recorded as an amendment. It is a setting,
  not one of the `--dangerously` switches of decision 1.4, which are still never passed.
- **The Azure MCP container is given `ASPNETCORE_URLS=http://+:8080`**, as Microsoft's sample does, so that the port
  it listens on is written down and matches the ingress and the probes (decisions 1.5 and 4.4).
- **A read-only root file system is not set for either container app** (decision 4.3). The Terraform provider in use
  (`azurerm` 4.81.0) has no argument for it on `azurerm_container_app`. The image is proved to start read-only by
  `scripts/image-proofs.sh`, in the dry run and before every publish.

## Alternatives considered

| Alternative | Benefits | Drawbacks | Reason not selected |
| --- | --- | --- | --- |
| **A. The App starts Azure MCP as a child process over stdio inside its own container, under the managed identity** (`AZURE_TOKEN_CREDENTIALS=prod`) | Uses the one transport this repository has already run end to end; no app registration; one container; upstream documents it as possible "if STDIO is required" | The App's image would have to carry Azure MCP (Node.js and the npm package, or the binary), which ADR 0001 and the README rule out ("never links, never forks"; the image carries no second runtime); the appliance's own container would hold the identity that reads Azure; upstream recommends HTTP for hosting; no path to on-behalf-of, which needs HTTP | Kept as the **fallback** if HTTP or the managed identity fails in the first deployment, by an amendment to this record |
| **B. A sidecar: both containers in one container app, Azure MCP on `127.0.0.1` with incoming sign-in switched off** | No app registration and no token in the App; one app to deploy; the two versions always roll together | Both containers can ask for the same identity's tokens, so the appliance could read the subscription directly; relies on `--dangerously-disable-http-incoming-auth`; `/health` is not served in that mode (fact 7); on-behalf-of would need the topology reworked; that one container can reach the other on `127.0.0.1` in Container Apps is documented only as "share ... network resources" | Wider reach for the appliance, and a `--dangerously` switch, for the sake of fewer objects |
| **C. Two apps, incoming sign-in switched off, trusting internal ingress alone** | No app registration, no token | Anything that ever runs in the environment can read as the identity; a `--dangerously` switch; internal ingress can still be exposed by an environment-level route (fact 19) | One line of defence where two are cheap |
| **D. A derived Azure MCP image with the flags baked in** (proposal section 18.2) | Follows the letter of upstream's command reference | A second image to build, scan, sign and publish; an Alpine base in an estate that builds on Debian 13 only | Microsoft's own sample passes arguments instead. Kept as the fallback of decision 1.3 |
| **E. On-behalf-of now** | Each person's own permissions; a per-person audit trail in Azure | Needs a person's token, a client application, a federated credential and consent, none testable before a hosted run exists; the standard sequence has no person | Deferred to its own record (decision 2.7) |
| **F. Move to Azure MCP 4.x** | Newer tools | Not the baseline the owner set (ADR 0001) | Not proposed |

## Consequences

**What gets better**

- Cloud Crawler can collect live Azure observations with no person signed in and no stored credential. Until now only a
  developer's computer could.
- The App gets a published, signed image that is pulled by digest, like its three siblings.
- The appliance holds no permission on Azure at all. Only the Azure MCP app's identity can read, and only through the
  read-only tools on the allow-list.
- The open question in ADR 0001 about the container's registry path is settled (fact 13).

**What it costs**

- Two container apps that are always on, a Log Analytics workspace, and the logs they write. This record puts no
  amount on that; the owner's cost records are where a price belongs.
- Three more objects to look after in the owner's directory and subscription: two identities and one app
  registration. None has a password, so none expires or needs a renewal reminder.
- The appliance now holds a token in memory. It is a token for the Azure MCP app only, but the sentence "the appliance
  itself never holds a token" in `edition.py` stops being true for `http` mode and is reworded in the first follow-up
  pull request.
- Every hosted observation is made by one shared identity. Azure's own logs show `id-cc-azmcp`, not a person; the
  ledger still records who asked for the run.
- Azure MCP Server sends usage telemetry to Microsoft by default (fact 17). The owner-approved proposal (section 18.7)
  keeps it on, so this record keeps it on, with a deployment variable that turns it off
  (`AZURE_MCP_COLLECT_TELEMETRY=false`). It is named here because it is the owner's choice. **Owner decision,
  2026-12-18:** telemetry stays on; the deployment variable that turns it off stays too.

**What stays "not yet"**

- The operator pane: the appliance is still headless, and in this record nothing outside the environment can call it.
- The persistent ledger: a restart or a new revision still empties the ledger, which is why there is exactly one copy.
- On-behalf-of (decision 2.7).
- The `cost-ceiling` detector and the cost collector, and so the Cost Management Reader role.
- Collectors beyond the standard sequence, scheduled runs, and anything "production": the labels stay.

**Risks**

- *The three unchecked things* (the image itself, the managed identity sign-in, a real call). The first deployment
  is where they are proven; "Validation" lists the checks, and alternative A is the fallback.
- *Arguments not honoured by the image* (fact 16). Fallback: the derived image, alternative D.
- *Azure MCP on a read-only or restricted file system.* The server writes key files at start (fact 18). The Azure MCP
  container is left with a writable file system unless a deployment shows it does not need one.
- *Docker Hub pull limits.* Container Apps pulls the appliance image from Docker Hub without signing in, and Docker
  limits anonymous pulls; Microsoft's own page warns that containers then fail to start. One replica that rarely
  restarts makes this unlikely, not impossible.
- *Reader is broader than the four tools need.* It can read the configuration of everything in the subscription,
  though no data and no secrets. Narrowing it is noted in decision 2.3.
- *A discrepancy in upstream's own sample.* It still sets `AZURE_MCP_INCLUDE_PRODUCTION_CREDENTIALS`, which the
  upstream changelog says was removed. This design does not set it.

## Validation

Implementation owner: the session that takes each follow-up pull request; the owner applies and tags.

**Pull request (a), the hosted connection** is done when:

- `CC_AZMCP_MODE=http` and the settings of decision 3.2 exist, with tests for every refusal (a plain `http://` address
  that is not this computer's own, `none` with a remote address, a stray setting with another mode, a missing
  audience or client id, a timeout out of range);
- `HttpAzureMcpHost` passes the tests the other two hosts pass (allow-list refusal before any request, parameters
  stored as hashes, the version check), plus tests for each `HostError` code and for both single retries, against a
  fake server and a fake identity endpoint, with no network;
- a test proves an unreachable server leaves the ledger without new evidence and the run with the error code;
- the logging tests prove no event of the new host carries an address, an audience, a token or an argument;
- the second contract test (HTTP, `127.0.0.1`, the same snapshot) passes in the `contract` job;
- `edition.py`, `.env.example`, the README's status and "Not yet" lists, `docs/configuration.md`,
  `docs/known-limitations.md`, `VALIDATION.md` and `CHANGELOG.md` say what now exists, and still say nothing was run
  against Azure.

**Pull request (b), the image, its publishing and the deployment code** is done when:

- `publish-images.yml` exists as decision 5 describes, with tests that hold the push gate (only the tag job has
  `id-token: write`; the dry-run job has no login step), and its dry run is green on `main`;
- `versions.env` records the Azure MCP image and digest, and `scripts/check-versions.sh` holds the Terraform default
  to it;
- `infrastructure/terraform/appliance-azure/` passes `terraform fmt -check`, `validate` and `test` in CI, and a test
  holds its Azure MCP arguments to the namespaces and flags in `mcp_host/contract.py`;
- the README has the owner's steps of decision 5.7 and a deployment runbook, and `infrastructure/README.md` and
  `docs/deployment.md` no longer say there is no published image or deployment code;
- the website repository's credential checklist has been gone down in a pull request there. This design adds no stored
  credential, so most rows will read "does not apply", but the checklist is how that is recorded.

**The decision is in effect** when the owner's first deployment shows all of these, each recorded in `VALIDATION.md`:
`GET /health` on the Azure MCP app answers `200`; a call to it without a token answers `401`; the appliance's
`/api/health` reports `azureConnectivity: http-managed-identity`; one `collection_run_azure` over a subscription the
owner chose returns evidence whose provenance says `azure-mcp`, server version `3.0.0` and identity mode
`managed-identity`; and the same run with Reader removed from `id-cc-azmcp` records error codes and writes no
evidence.

## Rollback or revisit trigger

- **Rolling back the hosted run** is one setting: `CC_AZMCP_MODE=off` (or `recorded`), and the appliance behaves as it
  does today. The `http` mode is added beside the others and replaces none of them.
- **Rolling back the deployment** is `terraform destroy` by the owner, which also removes the app registration and the
  role assignments. Nothing else depends on these resources.
- **A published image cannot be taken back.** A version that should not be used is replaced by a later version, and
  its tag can be removed on Docker Hub; anyone who pulled it by digest keeps it. That is why a manual run publishes
  nothing and the tag is the owner's.
- **Reopen this record** if the first deployment fails one of the three unchecked things (then alternative A or D, by
  amendment); when on-behalf-of is taken up (a new record); when the appliance needs a caller outside the environment
  (a new record for its ingress); when the persistent ledger arrives (the one-replica rule can go); or when ADR 0001
  is revisited for a later major version of Azure MCP Server.
