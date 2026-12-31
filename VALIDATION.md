# Validation record

Re-run on 2026-10-25 for the release-readiness change (branch `release/v0.1.0-readiness`), which sits on `main` at commit `ae2f271` (after the
Entra sign-in of pull request 34 and the `fastapi` 0.159.1 bump of pull request 36) and adds a release version guard, a dry run for the release
workflows and tests for both. Every row in "Ran" was run again in this session, except the rows that say CI. The numbers below are the outputs of the
commands as run on Python 3.14.6 (the repository's pin), uv 0.12.0 (and uv 0.11.32, the version the workflows install, for the wheel and SBOM rows),
Node.js 26.5.0 (CI uses 22) and Docker Desktop 29.9.2 on Windows. Earlier records are in the history of this file.

Re-run on 2026-10-25 for the release-hardening change (branch `release/v0.1.0-hardening`, from `main` at `0fd502e`), which answers an independent review of the release pipeline before its first tag. The rows for the version guard, the workflow rules, the workflow syntax, the action pins and the release itself below describe the pipeline as this change leaves it: one workflow, `publish-core.yml`; `release.yml` is gone. Commands ran on Windows with Python 3.14.6, uv 0.12.0, ruff, actionlint, shellcheck, zizmor 1.31.1 and yamllint (the last two through `uvx`), and gh 2.102.0.

Re-run on 2026-10-25 for the review-fixes change (branch `release/v0.1.0-review-fixes`, from `main` at `424b6b0`), which answers a second independent review of the merged release pipeline: the draft is re-read by id until its files are `uploaded`, the attestation wait is longer and bounded, a missing GitHub digest is said out loud, a new `scripts/pre-tag-check.py` guards the tagging step, the tag filter accepts only `vMAJOR.MINOR.PATCH`, and the README and the 0.1.0 changelog notes were corrected. Commands ran on Windows with Python 3.14.6, uv 0.12.0 (and 0.11.32 through `uvx`), gh 2.102.0, ruff, actionlint, shellcheck, zizmor 1.31.1 and yamllint.

## Ran

| Check | Command | Result |
| --- | --- | --- |
| Dependency resolution | `uv sync --frozen --all-packages` | 70 packages resolved; `mcp==2.3.0`, `fastapi==0.159.1`, `pydantic==2.14.1`, `pyjwt==2.15.1`, `httpx2==2.16.0`; no cloud SDK |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 65 files formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `requirements.lock.txt` matches `uv.lock` (hash-pinned) |
| Unit, security, acceptance | `uv run pytest -q --cov=packages --cov=src --cov-fail-under=96` | 514 passed, 1 deselected (the `azmcp` contract test); coverage 97.91 percent against the 96 percent gate. `main` before the review-fixes change had 459; that change adds 55 (2 for the version guard, 11 for the release publisher, 16 for the workflow rules, 26 for the new pre-tag check), which measure no product code, so the coverage figure is unchanged |
| Azure MCP 3.0.0 contract | `uv run pytest tests/contract -q -m azmcp` | 1 passed in 5.85 s: `npx @azure/mcp@3.0.0` started over stdio, `serverInfo.version` `3.0.0`, twelve tools across the seven namespaces matched `tests/contract/snapshots/azmcp-3.0.0-tools.json`; every tool the design calls is read-only and non-destructive |
| Azure MCP build identity | `npx -y @azure/mcp@3.0.0 --version` | `3.0.0+6369a8a7a9822e804f4986f67619dfcd28fc815b` (the `release/azure/3.x` branch head, not the tagged commit `61715e6a`; recorded in ADR 0001) |
| Known vulnerabilities | `uv run pip-audit -r requirements.lock.txt --strict` | No known vulnerabilities found |
| Startup refusal | `tests/security/test_startup_refusal.py` | A fresh process with `AZURE_CLIENT_SECRET` set exits 3 with a scrubbed `startup_refused` line |
| Zone-redundancy acceptance | `tests/acceptance/test_acceptance_zone_redundancy.py` | Passes in-process and over streamable HTTP (protocol `2026-07-28`): two contradicted, three supported, eight not applicable; score 60.0, coverage 1.0; one contradiction-kind proposal; verdicts equal the golden file |
| Wave-one acceptance | `tests/acceptance/test_acceptance_wave_one.py` | Passes in-process and over streamable HTTP: six claims over thirteen resources give 32 supported, 7 contradicted, 0 unknown, 39 not applicable; score 77.0, coverage 1.0; seven contradictions, five proposals; verdicts equal the golden file, which was checked by hand against the sample estate before it was committed. The scenario then accepts the decision and decides one proposal as a person: the actor id never appears in any result |
| Tool catalogue | `tests/unit/test_tools.py` | Fourteen tools without a host, fifteen with one; `adr_accept`, `review_decide` and `collection_run_azure` are the `human` caller class; eight are read-only; `adr_create`'s schema allows `draft` and `proposed` only; every refusal carries its code |
| Azure observations acceptance | `tests/acceptance/test_acceptance_azure_mcp.py` | Passes in-process and over streamable HTTP with the recorded host: `collection_run_azure` ingests five results (seven rows) under one run; the `New` Advisor record is contradicted citing one evidence id, the `Dismissed` one is accepted risk, the retirement opens a retirement-kind proposal due 2027-03-31, the initiative assignment is supported; score 45.5, coverage 1.0 |
| Engine wheel | `uv build --no-create-gitignore --package cloud-crawler-core --out-dir dist` then `python -I scripts/verify-core-wheel.py 'dist/cloud_crawler_core-*.whl'` (uv 0.11.32, the version `publish-core.yml` installs; the flag `--no-create-gitignore` was confirmed in that version with `uvx uv@0.11.32 build --help`, which lists it as "Do not create a `.gitignore` file in the output directory"; the verifier imports only the standard library, so the old `--with pydantic` download is gone) | `cloud_crawler_core-0.1.0-py3-none-any.whl` and the sdist built; the wheel verified: 22 files, the detector registry, the Azure MCP normaliser and the drift engine present, no cloud SDK or HTTP client import, no Azure endpoint, `Requires-Dist: pydantic<3,>=2.14` only |
| CI on `main` | `ci`, `security` and `CodeQL` workflows at `ae2f271` (CI, not run in this session) | All three succeeded: [ci 40193083107](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/40193083107), [security 40193083125](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/40193083125), [CodeQL 40193083174](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/40193083174). In the `ci` run the `image` job built the appliance image and its step "Startup refusal, non-root and health" passed, as did `lint`, `test` and `contract` |
| Appliance image, locally | `docker build -f infrastructure/docker/Dockerfile -t hcw-cloud-crawler-appliance:release-readiness .` then the four checks of the `ci.yml` `image` job against that tag (Docker Desktop, context `desktop-linux`; the task image was removed afterwards) | Built (229,604,113 bytes). With `AZURE_CLIENT_SECRET=x` the container printed `startup_refused` and exited 3; `python -m pip` is absent; `id -u` is 10001 and the image user is `10001:10001`; with the port published on 127.0.0.1 only, `GET /api/health` answered 200 with `"edition":"appliance"`, `"auth":"off"`, version 0.1.0 and the ten detectors, and the container log carried the one `warning` line (`auth: false, exposed: true`) of the unauthenticated start on `0.0.0.0`. So the image binds all interfaces by its own `CC_BIND_HOST=0.0.0.0`, as decided |
| SBOM | `uv export --locked --quiet --package cloud-crawler-core --no-dev --format cyclonedx1.5 -o sbom/cloud-crawler-core.cdx.json` (uv 0.11.32; `--locked` instead of `--frozen`, so a lockfile that is out of date fails the export instead of being trusted; the output is the same 2,281 bytes) | 2,281 bytes, CycloneDX 1.5, five components: `pydantic` 2.14.1, `pydantic-core` 2.50.1, `annotated-types`, `typing-extensions`, `typing-inspection`. Generated here; the attestation of it is not (see "Did not run") |
| Release version guard | `uv run python scripts/check-release-version.py`; `tests/unit/test_release_guard.py` | Prints `release version consistent: 0.1.0`. The 68 tests prove that each single disagreeing file, a non-`X.Y.Z` version, a wrong or malformed tag, a missing, undated, non-existent-dated, future-dated or empty changelog section, entries left under Unreleased (`[Unreleased]`, `[unreleased]`, `Unreleased`), a duplicate version heading, a `~~~` fence, link reference definitions at the end of the file, an HTML comment as the only content, a stray or wrong-version file in `dist/`, a wheel whose own version differs from its name, and a tagged commit that is not on the branch each fail (or are handled) with one clear line, and that `--rehearse` (the dry run) refuses what the tag run refuses and also a tag that already exists. A valid date more than a week old gives a warning and exit 0 (the guard refuses only dates that do not exist or are in the future). Run with `python -I` against the old and the new script, the six false greens of the review (lowercase and bracket-less Unreleased, a duplicate `0.1.0`, the date `2026-13-45`, a `~~~` fence that left the notes as `~~~`, link definitions appended to the notes, a lone HTML comment) were green before and are red or clean now |
| Workflow rules | `tests/unit/test_workflows.py`; `tests/unit/test_release_publish.py` | 49 tests pin the eight workflow files: every `uses:` is a full SHA with a version comment, every runner is `ubuntu-26.04`, top-level permissions are `contents: read`, no `--clobber`, the release is one workflow with the job order build, attest, release, pypi, nothing is published except by a pushed `v*` tag (a manual run can never publish, even if pointed at a tag, and fails at once off `main`), `attest` defaults to off, the tag filter is `v[0-9]+.[0-9]+.[0-9]+` (modelled with the documented filter rules: `v0.1.0` matches; `vtest`, `v0.1.0-rc.1`, `v0.1` and `v0.1.0.1` do not; the old `v*` matched them), the SBOM is exported with `uv export --locked`, the dry run uses the same guard calls as the tag, each job holds only its own permissions (`contents: write` in one job, `id-token: write` in two, none in `build`), both attestations use `actions/attest`, `concurrency:` never cancels, every job has a time limit, every job that downloads the files checks the sha256 list, the attestations are verified with the workflow, ref and commit named, and publishing is the last step of the release job. The 39 tests of `test_release_publish.py` run the draft, check and publish steps against a fake `gh`: a draft is created first; an existing release, a missing or extra file, a file not fully uploaded, a wrong digest, a draft that cannot be found, a failed publish request and a release that is still a draft afterwards each stop the release without making anything public. They also model a draft that is listed with stale or missing files, files in state `open` (GitHub's states are `uploaded` and `open`), a read of the draft by id that fails, a 403 and a 404 on the publish request, a refused draft creation that mentions workflows, a GitHub that reports no digest (a notice is printed), the longer attestation wait with its shared budget, and the job summary |
| Workflow syntax | `actionlint -shellcheck= -pyflakes= <file>` per file, then once with shellcheck on `publish-core.yml`; `uvx yamllint -c .yamllint.yaml .github/workflows/publish-core.yml`; `uvx zizmor --offline .github/workflows/publish-core.yml` | No findings other than the known `ubuntu-26.04` label message (actionlint does not know it); yamllint clean for `publish-core.yml`; zizmor: no findings. yamllint still reports long lines in `rehearse-self-merging-pr.yml` and `repository-admin.yml`, which this change does not touch. Syntax only: this does not run the workflows |
| Pre-tag check | `tests/unit/test_pre_tag_check.py` (26 tests; real git repositories, a fake `gh`) | `scripts/pre-tag-check.py --sha <full id> --tag vX.Y.Z` exits 1 unless the commit is the tip of `origin/main` (or an ancestor with `.github` and `scripts` identical), a dry run on `main` was green for exactly that commit with `build` and `attest` both successful, and the tag does not exist in the clone; a short or non-hex id, an unknown commit, a missing `origin/main`, a GitHub that cannot answer, and a directory that is not a clone are refusals, not passes. Not run against the real repository: no dry run exists yet |
| Mutation check of the new tests | A script applied one change at a time to `check-release-version.py`, `release-publish.py` or `publish-core.yml` and ran the matching test file (for example: duplicates not reported, `fromisoformat` removed, the future check removed, `~~~` fences dropped, link definitions kept, HTML comments counted, case-sensitive Unreleased, `--rehearse` skipping the tag checks or allowing an existing tag, the attestation flags `--source-ref`, `--source-digest` and `--signer-workflow` each removed, the SBOM predicate dropped, `--draft` removed, the draft checks or the final re-check skipped, an existing release ignored, the digest, state and extra-asset checks removed, the main-only guard removed, `attest` defaulting to true, the release or PyPI job losing its tag gate, `id-token` added to `build`, the deprecated wrapper back, `concurrency:` removed or cancelling, a strict flag removed from the release verify step, the sha256 check removed from `pypi`) | 38 of the 39 changes were detected by a failing test at the first attempt. The survivor (link definitions counted as content in `has_content`) led to one new assertion, after which it is detected too. A second round on the review-fixes change applied 24 more changes (the listing's copy of the draft trusted, one read only, no stop for problems time cannot fix, state `open` accepted, flat attestation pauses, no shared wait budget, a missing digest passing silently, no workflows note or cleanup instructions, no job summary, the pre-tag checks for ancestry, tip, differing `.github`/`scripts`, `attest`, the dry-run commit, the id format and the existing tag each removed, the stale-date warning always on or never on, the old `v*` filter, `--frozen`, and a missing job time limit): all 24 were detected by a failing test at the first attempt |
| Action pins | `gh api repos/<owner>/<repo>/git/ref/tags/<tag>` (annotated tags dereferenced) and `.../releases/latest` for every `uses:` in the release workflow | Every pinned SHA is the commit its version comment names, and each is the newest stable release of its action at the time of the check: `actions/checkout` v7.0.1, `actions/setup-python` v7.1.0, `actions/upload-artifact` v7.0.2, `actions/download-artifact` v8.0.2 (new, `9000827`), `actions/attest` v4.2.2 (`1e69f48`, a commit, not an annotated tag). `actions/attest-build-provenance` is no longer used: its README says that from version 4 it is only a wrapper and that new implementations should use `actions/attest`. The other workflows were not re-checked in this change |
| Azure MCP host | `tests/unit/test_mcp_host.py` | The allow-list refuses other tools before any request; `AZURE_*` variables are not passed to the child except `AZURE_TOKEN_CREDENTIALS`; parameters are stored as hashes; a failed source is recorded by code and the run continues |

## Ran for Entra sign-in (ticket #8, ADR 0004)

Run on the branch `claude/sweet-einstein-4y648v` on 2026-10-24, Python 3.14.6, uv 0.11.32, Node.js 22.22.0, in a session with no Azure and no Entra
access. These rows are about this change only; the rows above were not re-run for it, apart from the full test suite, which includes them.

| Check | Command | Result |
| --- | --- | --- |
| Lint, format, lockfiles | `uv run ruff check . && uv run ruff format --check . && bash scripts/check-lockfiles.sh` | All checks passed; 62 files formatted; `requirements.lock.txt` matches `uv.lock` (PyJWT 2.15.1 was already locked through `mcp`, so only the "via" line and the direct requirement changed) |
| Full suite and coverage gate | `uv run pytest -q --cov=packages --cov=src --cov-report=term-missing` | 302 passed, 1 deselected (the `azmcp` contract test); coverage 97.91 percent against the 96 percent gate |
| Entra validation, no network | `tests/unit/test_entra_auth.py` (66 tests) | An RSA key is generated at test time and served as a local key set. Valid v2.0, v1.0, client-id-audience, list-audience and in-skew tokens pass. Refused with the same 401 body: expired, expired beyond the skew, `nbf` in the future, wrong audience, wrong issuer, another tenant's issuer, wrong `tid`, missing `tid`, `oid`, `exp`, `nbf` or `aud`, unknown, missing and non-text `kid`, a token signed by another key, `alg: none`, HS256 keyed with the public key, RS384, a tampered payload, a non-JWT, two `Authorization` headers, an over-long token. `/api/*`, `/mcp` (GET, POST, DELETE) and unknown paths answer 401 without a token; `/api/health` stays open and flat. Key set caching, refetch cooldown, rotation, outage (503) and the default HTTPS fetcher (https only, status, size cap, no redirect) are covered |
| The actor comes from the token | same file | A typed `actorId` naming someone else is refused by `adr_accept`, `review_decide` and `adr_create` over streamable HTTP with a real token, and nothing changes; with no typed id the recorded actor is the sha256 of the token's `oid`; a matching id in any letter case is accepted; an app-only token, a token without the scope and a token with `idtyp: app` get `forbidden` from the human-class tools but can call the model-class ones; the scope is a setting; with sign-in off the typed actor works as before |
| Logs carry no token | same file | Three rejected requests produce exactly three `request_error` lines with the status and the words `expired`, `signature`, `missing`; the token, its payload segment, the object ids, the tenant id, the audience and the key id appear nowhere in the output |
| Startup | `tests/unit/test_main_entry.py`, `tests/unit/test_entra_auth.py` | `CC_AUTH_MODE=entra` without a tenant or audience exits 3 with the setting named; `CC_ENTRA_*` with sign-in off exits 3; the server binds `127.0.0.1` by default and `0.0.0.0` only with `CC_BIND_HOST`, with one `warning` line when that is unauthenticated |
| Real process smoke test | `CC_AUTH_MODE=entra ... uv run python -m cloud_crawler_appliance`, then `curl` | `POST /mcp` without a token answered `401` with `www-authenticate: Bearer`; `GET /api/health` answered 200 with `"auth": "entra"` |
| Azure MCP 3.0.0 contract | `uv run pytest tests/contract -q -m azmcp` | 1 passed (the real server over `npx`, no Azure sign-in); the snapshot is unchanged |
| Known vulnerabilities | `uv run pip-audit -r requirements.lock.txt --strict` | No known vulnerabilities found |

## Ran for the unauthenticated-start refusal, the role check and the real-tenant runbook (ticket #8, ADR 0004 amendment)

Run on the branch `cc/auth-hardening-8` on 2026-10-26, from `main` at `8142b69`, Python 3.14.6, uv 0.12.0, Docker Desktop 29.9.2 (context `desktop-linux`),
PowerShell 7.6.7 on Windows, in a session with no Entra tenant and no Azure access. No version, lockfile or dependency changed.

| Check | Command | Result |
| --- | --- | --- |
| Lint, format, lockfiles, version guard | `uv run --frozen ruff check .`, `ruff format --check .`, `bash scripts/check-lockfiles.sh`, `uv run --frozen python scripts/check-release-version.py` | All passed; the guard answered `release version consistent: 0.1.0` |
| Full suite and coverage gate | `uv run --frozen pytest -q --cov=packages --cov=src` | 598 passed, 45 skipped (the tests that need `bash` and `jq`), 1 deselected (the `azmcp` contract test); coverage above the 96 percent gate |
| Refusal, opt-out, role check | `tests/unit/test_auth_hardening.py` | Sign-in off on `0.0.0.0`, `::` and two documentation addresses (one IPv4, one IPv6) is refused through `Settings.from_env`, through the constructor and through `main()` (exit 3, the setting named, uvicorn never called) and in a fresh process; loopback starts; only a clear yes is an opt-out; the opt-out beside `entra` is refused; roles with sign-in off are refused; a token with the role passes, with none of them (absent, empty, other, wrong case, a string, a mixed list, an object, the role name as a scope, an app-only token) gets `403` with one fixed body that names no role and no `WWW-Authenticate`; no token, a bad token and a wrong-audience token with the role stay `401`; `/api/health` stays open; the denial is logged as a status and the word `role` only; a person with the scope and the role can accept a decision, an app-only token with the role cannot; the Dockerfile never sets the opt-out and only `ci.yml` uses it |
| Runbook, static | `tests/unit/test_runbook.py` | The role value (`CloudCrawler.Access`) differs from the scope value (`access_as_user`), the scope equals the appliance's default human scope, the role is a valid `CC_AUTH_REQUIRED_ROLES`, all seven calls are present with their expected answers, no secret is created and no token is printed, no placeholder is left, and each step is at most 40 lines |
| Mutation checks | a script that broke one guard at a time and ran `tests/unit` and `tests/security` | 13 of 13 broken guards made at least one test fail: refusal removed, opt-out allowed beside `entra`, any text counted as the opt-out, `authorize` skipped, role check always passing, all-roles instead of any-role, a non-list `roles` claim trusted, a 403 body that names the role, 401 instead of 403, the opt-out in the Dockerfile, role equal to scope in the runbook, scope different from the default, the opt-out dropped from CI |
| Image, local runtime | `docker build -f infrastructure/docker/Dockerfile`, then the `ci.yml` step "Startup refusal, non-root and health" extracted and run with Git Bash against that image, plus the single `docker run` commands | The step exited 0. A bare `docker run` printed `startup_refused` naming `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK` and exited 3; with the opt-out `GET /api/health` answered and the container log carried the one `warning` line; with placeholder Entra settings `/api/health` said `"auth":"entra"` and `/api/nope` without a token answered 401; the opt-out together with `CC_AUTH_MODE=entra` exited 3; `AZURE_CLIENT_SECRET` still exited 3. The image and the containers were removed afterwards |
| Runbook commands, parsed and exercised without Entra | PowerShell parser over all 10 blocks; the JSON bodies of steps 1 and 2 built and read back; the step 5 `curl.exe` calls (the header array, `--data-binary "@file"`, `-w`) against a local sign-in-off server | 0 parse errors; the bodies hold one role, one scope, token version 2 and the `api://` identifier; `tools/list` answered 200 and `adr_accept` on an unknown decision answered `not_found: no such decision`. This proves the shell syntax and the request shapes, not what Entra answers |
| Markdown, workflow lint | `markdownlint-cli2` (README, CHANGELOG, `docs/**`), `yamllint -c .yamllint.yaml`, `zizmor --offline` on `ci.yml` | 0 errors; clean; no findings. `actionlint` reports only `ubuntu-26.04` as an unknown runner label (already present before this change) |

**Not run, and why:** the runbook itself (it needs a sandbox Entra tenant: whether `az ad app create`, the two `az rest` calls, the app role assignment and the Azure CLI pre-authorization behave as written, and whether a real token carries `roles` as assumed, are all unobserved); the changed `ci.yml` image job on a GitHub runner (the same step ran locally on Docker Desktop); the image scan (`image-scan.yml`) on the new image. The runbook has since been run: see the next section.

## Ran for the real-tenant sign-in check (ticket #8, README runbook "Checking sign-in against a real tenant")

Run on 2026-10-26 in the owner's demo Microsoft Entra directory, for the demo subscription only, with the owner's authorisation,
from a fresh clone of `main` at [`b9ffc9b`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/commit/b9ffc9b70537e05a6df07fbc1d3fd2e577684b14).
PowerShell 7, Azure CLI 2.91.0, uv 0.12.0, curl 8.21.0, Windows 11. The result is recorded in
[issue #8](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/8#issuecomment-6409098598); this entry restates it,
and the documentation change that added this entry did not repeat the run. No tenant id and no application id is written
down here, on purpose.

The seven calls (steps 5 and 6 of the runbook). Every one answered what the runbook says it should:

| Call | Expected | Observed |
| --- | --- | --- |
| 1. `GET /api/health`, no token | `True entra` | `True entra` |
| 2. `POST /mcp`, no token | 401 | 401 |
| 3. `GET /api/nope`, junk token | 401 | 401 |
| 4. `GET /api/nope`, token for the wrong audience (an Azure Resource Manager token) | 401 | 401 |
| 5. `GET /api/nope`, valid token | 404 (the token passed every check; the route does not exist) | 404 |
| 6. `POST /mcp` with `tools/list`, valid token | 200 | 200 |
| 7. `GET /api/nope`, valid token, role `CloudCrawler.NotAssigned` required | 403 with the body `{"error":{"code":"forbidden","message":"this identity is not allowed to use the service"}}` | 403 with exactly that body |

Also checked, and also as expected:

| Check | Expected | Observed |
| --- | --- | --- |
| Step 3, read back from Entra | `appRoles` `["CloudCrawler.Access"]`, `scopes` `["access_as_user"]`, `tokenVersion` 2, `identifierUris` `["api://<app id>"]` | Exactly that |
| Step 5, optional person check: `adr_accept` on `dec_none` | Text containing `not_found: no such decision`, not `forbidden` (the token counted as a signed-in person) | `Error executing tool adr_accept: not_found: no such decision` |
| Step 7, start-up refusal (sign-in off, `CC_BIND_HOST` `0.0.0.0`) | One `startup_refused` line naming `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK`, exit code 3, nothing listening | That line, `exit code: 3`, no listener on port 8080 afterwards |
| Listening address in steps 4 to 6 | `127.0.0.1` only | One listener, `127.0.0.1:8080` |
| Step 8, clean-up | The app list prints `[]` | `[]` for the app registration and for a service principal of the same name; the server stopped; the temporary files and the `CC_*` variables gone; the clone deleted |

What the real tokens contained, read by decoding each token on the machine (a token was never printed or stored). The valid
token: `ver` 2.0, `aud` equal to the API's bare client id, `iss` `https://login.microsoftonline.com/<tenant>/v2.0`, `scp`
`access_as_user` and `roles` `CloudCrawler.Access`. The wrong-audience token: `aud` `https://management.core.windows.net/` and
`ver` 1.0. The appliance's own event lines recorded the reasons `missing`, `malformed` and `audience` (calls 2, 3 and 4) and
`role` (call 7), and no content. Because the valid token passed every check, the appliance's own fetch of Entra's signing
keys and its signature check worked on a real token; that is read from the 404 and the 200, not a separate observation.

Differences from the written runbook: step 1 starts with `az login`, which was not run because the session was already signed
in to the demo directory (running it could have switched directory). The commands were run from script files instead of
pasted; the scripts added only a scope check before each part, a retry loop around the token request and the role assignment
(neither needed a retry), the local reading of the token's claims and a stop-and-wait around the server, and steps 4 to 7 ran
in one PowerShell process so the token stayed in a variable. No runbook command needed fixing.

What this run did not cover is the "Entra sign-in beyond the 2026-10-26 sandbox run" row under "Did not run".

## Ran for the leftover cleanup and the image scan (tickets #12 and #15)

Run on the branch `cc/template-cleanup-image-scan` on 2026-10-25 (the scan and the image on `main` at `0fd502e`; the branch was then rebased onto `main` at `fa1f38a`, which changes no file the image contains, and the test, lint and guard rows were run again there), Python 3.14.6, uv 0.12.0, Docker Desktop 29.9.2 on
Windows (context `desktop-linux`), actionlint, shellcheck, yamllint and zizmor 1.31.1 from their latest releases. These rows are about this change
only. Nothing was pushed to a registry and no workflow was started.

| Check | Command | Result |
| --- | --- | --- |
| Base image digest re-resolution | `docker buildx imagetools inspect python:3.14.8-slim-trixie@sha256:a2b82f3c...` and the same command on the bare tag | The pinned digest still resolves to the Docker Official Image index for `python:3.14.8-slim-trixie`. The tag itself now points at a different index, `sha256:fbecd461fc72d21b2143c6eaba25143738079154a6d0ea3da3aec724f50eed4a`, so the base image was rebuilt after the pin was taken. The pin was left alone (a new base image is a separate, reviewed change); the open marker in `versions.env` is replaced by this finding. The Dockerfile writes the digest out in full on each `FROM` line and does not read `versions.env`; nothing in CI or the tests compares them, so `versions.env` is documentation only and the two must be changed together by hand (see `infrastructure/README.md`) |
| Image scan, the whole script | `bash scripts/scan-image.sh` (builds `hcw-cloud-crawler-appliance:scan`, removed afterwards) | Exit 0. Gate (fixable HIGH and CRITICAL): pass. Findings not accepted in `.trivyignore.yaml`: 0. Trivy 0.76.1 by digest `sha256:790fd66d...`, database updated 2026-10-25 12:57 UTC |
| What the scan found, all severities | Trivy 0.76.1 JSON report of the same image, read with a throwaway script | Debian 13.7 packages: 164 findings (0 CRITICAL, 44 HIGH, 58 MEDIUM, 61 LOW, 1 UNKNOWN); none has a fixed version. The 44 HIGH findings are 8 distinct vulnerabilities over 17 packages: CVE-2025-69720 (ncurses), CVE-2026-16742 (systemd), CVE-2026-54369 (acl), CVE-2026-76642, CVE-2026-78408, CVE-2026-78409 and CVE-2026-78410 (util-linux), CVE-2026-9538 (perl-base, fix deferred by Debian). Python packages: 0 findings of any severity |
| The reasons in the register | A disposable container from the built image (`--network none --cap-drop ALL --read-only`) | `/etc/fstab` has no active entries; `systemd-homed`, `homectl`, `getfacl` and `setfacl` are absent; `Archive::Tar` is not installed (`perl -MArchive::Tar` fails); `infocmp`, `nsenter`, `mount` (setuid) and `su` (setuid) are present; the image user is `10001:10001`. The reasons in `.trivyignore.yaml` rest on these facts and on the CVE descriptions; they are an analysis, not proof that the flaws are unreachable, and the owner has not yet accepted them |
| The register is read by Trivy | The same image with a trial file | An entry hides its finding; an entry with `expired_at` in the past does not (the finding came back); the extra `owner` field is accepted |
| The gate fails on a fixable finding | `bash scripts/scan-image.sh python:3.13-slim` (an older image already in the local store, scanned only) | Exit 1: 5 HIGH or CRITICAL findings with fixes (setuptools, urllib3), reported as "gate FAIL" |
| The register check warns | The same script with an empty register (`vulnerabilities: []`), and with one entry expired | Empty: "not accepted: 8". One entry expired: "not accepted: 1". Both still exit 0 (the gate is about fixable findings only). The real register was restored afterwards |
| Register tests | `tests/unit/test_image_scan.py` (30 tests) | A sound entry passes; each of no reason, a one-word reason, no owner, a bad owner, no expiry, a malformed date, a past date, a date more than 180 days ahead, a made-up id, an unknown field and a duplicate id is reported; a register the parser cannot read is an error. Mutation check: with one real entry set to a past date, and then with one owner line deleted, `test_the_register_is_sound_today` failed with the entry named |
| Lint, format, lockfiles | `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `bash scripts/check-lockfiles.sh` | All checks passed; 68 files formatted; the lockfile export matches `uv.lock` |
| Unit, security, acceptance | `uv run --frozen pytest -q --cov=packages --cov=src --cov-fail-under=96` | 459 passed, 1 deselected (the `azmcp` contract test); coverage 97.91 percent against the 96 percent gate. This change adds 32 tests (30 for the scan and the register, 2 from the new workflow file in the parametrized workflow rules); they measure no product code |
| Release version guard | `python scripts/check-release-version.py` | `release version consistent: 0.1.0` |
| Workflow and script syntax | `actionlint -shellcheck= -pyflakes= <file>` per workflow; `shellcheck scripts/scan-image.sh`; `yamllint -c .yamllint.yaml` on the new and changed YAML; `zizmor` on `image-scan.yml` and `security.yml` | actionlint: only the known `ubuntu-26.04` label message on every file. shellcheck: clean. yamllint: clean for `image-scan.yml`, `security.yml`, `.trivyignore.yaml`, the issue forms, `dependabot.yml` and `.coderabbit.yaml`; it still reports line-length and end-of-file findings in `rehearse-self-merging-pr.yml` and `repository-admin.yml`, which this change does not touch. zizmor: no findings (one informational note, a missing job name, was fixed). Syntax only: this does not run the workflow |
| The ticket's own validation grep | The `grep -rn` in ticket #12 (placeholder owners, the missing template document, the open verification marker) over `README.md`, `VALIDATION.md`, `CONTRIBUTING.md`, `.github` and `infrastructure` | No hits |

## Ran for the documentation site (ticket #11)

Run on the branch `cc-sweep-pages-site` on 2026-10-25 from a fresh clone of `main` at `7afaf3b`, Python 3.14.6, uv 0.12.0
(and `uvx uv@0.11.32 lock --check`, the version the workflows install), Windows. Nothing was published and no workflow was
started for this change.

| Check | Command | Result |
| --- | --- | --- |
| The site builds from the repository's own files | `uv sync --locked --only-group docs`, then `uv run --locked --only-group docs python scripts/build-pages.py` | `built 10 pages in _site; every internal link and fragment resolves` (home, the ADR index, four ADRs, validation, release notes, contributing, security policy) |
| The link check can fail | A copy of the built site with a missing page, a missing `#fragment`, a plain `http://` link and no viewport tag | All four were reported by `check_site`; the real build reports none |
| The lock still matches | `uv lock --check` with uv 0.12.0 and with uv 0.11.32; `bash scripts/check-lockfiles.sh` | Both pass; the lockfile export is unchanged (the new `docs` group is not in `requirements.lock.txt`) |
| Lint, format, tests | `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -q --cov=packages --cov=src` | All checks passed; 525 passed, 45 skipped on Windows (no `bash` and `jq` for `test_repository_admin_required_checks.py`), 1 deselected; the 4 new workflow tests are among the passes |
| Workflow syntax | `yamllint -c .yamllint.yaml` and `actionlint` on `pages.yml` | yamllint clean; actionlint only the known `ubuntu-26.04` label message |
| Looks right | Microsoft Edge headless screenshots of `index.html` and one ADR at 1280 pixels, and of `validation.html` at 500 pixels (the smallest width headless Edge uses) | Readable, no sideways scrolling at 500 pixels, dark theme applied. A screenshot at 390 pixels was cut off by the headless minimum width, so a real phone was not checked |

### Guide pages added to the site (ticket #11)

Run on 2026-10-25 on the branch `cc/pages-docs-pages-1`, from `main` at `189ebf7`. The builder now also renders the guide pages kept in `docs/` (Product overview, Architecture, Known limitations and Security overview in this change; the others follow). A page in `docs/` that `DOC_PAGES` in `scripts/build-pages.py` does not list fails the build, so no page can exist without a menu entry. `uv run --locked --only-group docs python scripts/build-pages.py` built 14 pages and every internal link and fragment resolved; `tests/unit/test_build_pages.py` (builds the whole site into a temporary folder, checks the not-production notice on every page, the menu, and that the checker reports a broken link) and `tests/unit/test_workflows.py` passed; `markdownlint-cli2` reported 0 issues on `docs/*.md`. The text of these pages was checked against the code, the settings file `.env.example`, `README.md` and this file; the sign-in and Azure host statements repeat what this file already says is untested.

### Remaining guide pages written as procedures (ticket #11)

Run on 2026-10-25 and 2026-10-26 on the branch `cc/pages-guides-final`, first from `main` at `8142b69` (the commit tagged `v0.1.0`), then again after merging `main` at `860c47b` (the sign-in hardening of ticket #8), on Windows 11 with PowerShell 7 and Git Bash. Quick start, Installation, Configuration, Deployment, Operations, Testing and Troubleshooting were written as numbered procedures, and every command on them was run, or read from the code, before it was written down. Run for real: the Quick start start-up and health call in Git Bash (`curl`) and in PowerShell (`Invoke-RestMethod`) against the recorded host (`ok` true, `azureConnectivity` `recorded`, `auth` `off`, `production` false); the `startup_refused` refusal for `AZURE_CLIENT_SECRET` (exit 3, from source and in the container), for `CC_AUTH_MODE=entra` without a tenant id, for a stray `CC_ENTRA_*` or `CC_AUTH_REQUIRED_ROLES` setting, and for sign-in off on `0.0.0.0` (exit 3, from source and in the image, whose bare `docker run` now fails); the opt-out start with `-e CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true` (health `auth` `off`, one `warning` line, in both shells); the port-in-use message; `421` for a foreign `Host` header and `403` for a foreign `Origin` on `/mcp`; sign-in on with made-up ids, with and without `CC_AUTH_REQUIRED_ROLES` (health shows `auth` `entra`, `POST /mcp` without a token is `401`, from source and in the container with `-e NAME` passing, in both shells); the image build as `hcw-cloud-crawler-appliance:dev`, `docker run -d --rm --name`, `docker logs`, `docker restart` (a `shutdown` then a `startup` line), `docker stop` and the `docker tag` used for rollback; and every command of the Testing page: `ruff check` and `ruff format --check`, `pytest` with the 96 percent gate, `check-release-version.py`, `check-lockfiles.sh`, `pip-audit`, the contract test, `build-pages.py` (every internal link and fragment resolved) and `scan-image.sh` on the built image (gate PASS). `markdownlint-cli2` reported 0 issues on `docs/*.md`. Each outside link on the pages was fetched and returned its page. Read from the code and not run: the `403` for a valid token without the required role (the unit tests cover it; no real or minted token was sent by hand), the live Azure sign-in of the `stdio` mode (`az login` then `CC_AZMCP_MODE=stdio`), a real Entra registration and the README runbook "Checking sign-in against a real tenant", the Ctrl+C stop of a foreground program, the message Docker Desktop prints when its engine is stopped, and the two-copy statement (it follows from the in-memory ledger). The real Entra registration and the README runbook have since been run: see "Ran for the real-tenant sign-in check".

## Ran for the redaction pattern fix (ticket #53)

**Correction (2026-10-26, later the same day).** An independent review found that the look-behind-only pattern tested below leaked: a token glued to a preceding letter, digit, `_` or `-` kept its header readable, and a truncated, opaque-payload or unsigned token was not redacted at all. The old pattern had redacted all of those. The tests below passed because they pinned that behaviour as "the one behaviour change", and the sentence "decided in the ticket" had no record behind it. The rows below say what was run then; the next section says what was run to fix it.

Run on 2026-10-26 on the branch `cc/redaction-linear-53`, from a fresh clone of `main` at `a2c5154`, Windows 11 with PowerShell 7 and Git Bash, Python 3.14.6, uv 0.12.0, Node.js 26.5.0. Nothing reached Azure, a registry or a workflow.

| Check | Command | Result |
| --- | --- | --- |
| The problem reproduced before the fix | `uv run --frozen pytest packages/cloud-crawler-core/tests/test_redaction_linear_time.py` with `redaction.py` unchanged | 6 failed, 160 passed. The five timing tests failed (for example `_SECRET_SHAPED` on `"eyJ" * n`: 55.1 times slower on 8 times the text, where linear is about 8 and quadratic about 64), and so did the test that pins the one behaviour change. Every test of a shape that must still be redacted passed on the old pattern, so they describe behaviour that is kept |
| Measured cost, old and new pattern | A throwaway script: one `search` plus one `sub` on `"eyJ" * (n // 3)` | 3,000 characters: 5.5 ms old, 0.1 ms new. 24,000: 313 ms old, 0.9 ms new. 65,535: 2,155 ms old (about 1.1 s for one pass, matching the ticket), 2.4 ms new |
| The fix | `uv run --frozen pytest packages/cloud-crawler-core/tests/test_redaction_linear_time.py packages/cloud-crawler-core/tests/test_redaction.py` | 174 passed in about 10 s. The existing redaction tests pass unchanged |
| Every pattern against a hostile set | The same file: every `re.Pattern` in `redaction` (`_GUID`, `_SUBSCRIPTION_PATH`, `_SECRET_SHAPED`, `_DENIED_KEYS`) against 30 text families (repeated `eyJ` with and without a dot, a short second segment, many dots, long token runs, every literal the module looks for repeated and one character short, and so on), at 16,384 and 131,072 characters | None grows more than a linear amount. The other alternatives (`AccountKey=`, `SharedAccessKey=`, `sig=`, `ghp_`, the private key header) were already linear and are now covered by the same check |
| Noise margin of the timing check | A throwaway script that repeats all 120 pattern and family pairs, one attempt each | Worst single-attempt ratio over 6 rounds: 14.9 with the machine idle, 13.4 with 48 busy processes on 24 logical processors. The limit is 24, a result over it is measured again (smallest of three counts), and the old pattern measures 55 |
| The check would have caught the old pattern | `test_the_check_itself_would_have_caught_the_old_pattern` | Passes: the legacy pattern, kept in the test, grows more than the limit on 3,000 to 24,000 characters |
| Mutation checks | A script that rewrote `_SECRET_SHAPED` in 12 ways and ran the two redaction test files | 11 killed. Killed: the old pattern restored, the look-behind removed (possessive kept), the first or second token segment one character longer, the `ghp_` alternative removed or one character longer, `AccountKey=` one character longer, `sig=` one character shorter, the look-behind without `_`, a quadratic pattern added to the module, and the private key header made quadratic. **Survived: removing the possessive quantifier alone.** With the look-behind in place the greedy form is also linear, so the possessive is defence in depth and not what the timing check guards |
| Lint, format, lockfiles, version | `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `bash scripts/check-lockfiles.sh` (Git Bash), `python scripts/check-release-version.py` | All checks passed; 76 files formatted; the lockfile export matches `uv.lock`; `release version consistent: 0.1.0` |
| Unit, security, acceptance | `uv run --frozen pytest -q --cov=packages --cov=src` | 784 passed, 45 skipped (`bash and jq are required` in `test_repository_admin_required_checks.py`), 1 deselected (the `azmcp` contract test); coverage 97.95 percent against the 96 percent gate. `main` had 613 passed, so this change adds 171 tests, all in `test_redaction_linear_time.py` |
| Azure MCP 3.0.0 contract | `uv run --frozen pytest tests/contract -q -m azmcp` | 1 passed in 7.7 s (`npx @azure/mcp@3.0.0` over stdio; no Azure call). The engine is not involved; it was run because the ticket asks for the contract tests to stay green |

## Ran for the redaction regression fix (ticket #53, follow-up to pull request 59)

Run on 2026-10-26 on the branch `cc/redaction-no-leak-53`, from a fresh clone of `main` at `dc1b42c` (the squash commit of pull request 59) on drive D:, Windows 11 with PowerShell 7 and Git Bash, Python 3.14.6, uv 0.12.0, Node.js 26.5.0, markdownlint-cli2 0.24.0. Nothing reached Azure, a registry or a workflow. `make` is not installed on this machine, so the lines inside `make lint`, `make test` and `make test-contract` were run directly. A "throwaway script" is a script kept outside the repository.

| Check | Command | Result |
| --- | --- | --- |
| The regression reproduced on `main` | A throwaway script loads `redaction.py` by file path and runs `_SECRET_SHAPED.sub` on 5 token shapes (three-part, truncated two-part, opaque payload, unsigned with a trailing dot, five-part encrypted) after 12 preceding strings, next to a copy of the pattern from before the ticket | 45 of the 60 rows show pieces of a token that the old pattern hid. After `Bearer%20`, `%3D`, `%22`, an escaped `\n`, an escaped `\u0022`, `x-`, `a`, `7` or `_`: a three-part token keeps its header; a truncated or unsigned token keeps header and claims; an opaque-payload token is not redacted at all (header, payload and signature); a five-part token keeps header and key. After nothing, a space, `Bearer` and a space, or a real newline, nothing differs. After the fix, 0 of 60 |
| The existing tests did not catch it | `uv run --frozen pytest packages/cloud-crawler-core/tests/test_redaction_linear_time.py packages/cloud-crawler-core/tests/test_redaction.py` on unmodified `main` | 179 passed. `test_a_token_glued_to_a_preceding_word_character_keeps_its_header_but_not_its_claims` pinned the leak and passed |
| A first candidate was tried and rejected | A throwaway differential of the whole alternation against the pre-ticket pattern, with the token alternative replaced by the candidate (look-behind, skip to the first `eyJ`) and nothing else | The token alternative alone is correct (200,000 rounds of a reviewer's script, 0 misses). In the whole alternation it is not: a look-behind reads characters an earlier match consumed, so `sig=` plus 20 characters, then `-` or `_`, then a token left the whole token readable (the same for `AccountKey=`, `SharedAccessKey=` and a private key header followed by a token). 202, 229 and 223 texts out of 300,000 (3 seeds) lost something the old pattern redacted. The fix therefore adds the optional token tail to those four alternatives. Two separate passes (keys first or tokens first) were tried and were worse (894 and 443 texts per 300,000 in one seed) |
| The fix and the new tests | `uv run --frozen pytest packages/cloud-crawler-core/tests/test_redaction_secret_shaped.py packages/cloud-crawler-core/tests/test_redaction_linear_time.py packages/cloud-crawler-core/tests/test_redaction.py` | 457 passed in about 20 s. 229 of them are in the new file `test_redaction_secret_shaped.py`: named cases for the 5 shapes after 9 glued and 10 ordinary preceding strings and after each key or header unit; the keyword cuts, a key value running into a token, a `ghp_` match next to a token and non-ASCII letters in front of a token, each pinned; 198 enumerated layouts and 20,000 seeded random sequences compared with the pre-ticket pattern; a seeded fuzz of 300,000 texts over the whole alternation. They are samples, not a proof |
| The whole-alternation fuzz, counted | `whole_alternation_fuzz(pattern, 300_000, 20261026)` in that file (38 atoms, including single `e`, `y`, `J`, `%2B`, `.eyJ` and a non-ASCII letter) | Engine pattern: 0 losses outside the two counted kinds of cut, 27 texts with a keyword cut (a token's second segment runs into a keyword; ceiling 34) and none with a signature cut (ceiling 0). The pull request 59 pattern: 694 unexplained losses. The candidate without the key tails: 135. A separate 3 x 300,000 round run of a longer harness found 81 texts with a cut, and one text where the old pattern had redacted the signature of a token only because a preceding `ghp_` match pre-empted the token (the engine's pattern stops at the end of the second segment, as it always did) |
| Every pattern against the hostile set | The same hostile-set test in `test_redaction_linear_time.py`, now 42 families (the 30 from before and 12 that chain `sig=`, `AccountKey=`, `SharedAccessKey=`, `ghp_` values and private key headers with long runs of `eyJ`, with and without dots), at 16,384 and 131,072 characters. A throwaway script printed the growth of `_SECRET_SHAPED` on each | Growth between 7.6 and 8.5 times for 8 times the text (linear is about 8, the limit in the test is 24). An earlier 12-family subprocess check on the same pattern gave 5.6 to 8.3 |
| The timing check still fails quadratic patterns | `test_the_check_itself_would_have_caught_the_old_pattern` and the new `test_the_check_would_also_have_caught_a_required_key_tail` | Both pass: the legacy pattern, and a pattern whose key tail is not optional, each grow more than the limit |
| The new tests fail the earlier versions | The same three files with `redaction.py` rewritten to the pull request 59 pattern, and to the candidate without the key tails | 111 failed (110 in the new file, 1 in the old file: the flipped test) and 38 failed |
| Mutation checks | A throwaway script rewrote `_SECRET_SHAPED` in 26 ways, one at a time, and ran the three redaction test files; `redaction.py` was restored byte for byte after each run | **20 killed by a completed run**: the pull request 59 pattern; the candidate without the key tails; the look-behind removed (the timing check on `eyj-repeats-without-a-dot`, 63 s); the prefix skip removed; a greedy prefix skip (timing, 33 s); no tail on `AccountKey=`, on `SharedAccessKey=`, on `sig=` or on the private key header (each by the key-layout cases and the fuzz); the tail not optional; the tail needing one prefix character; the tail without the prefix skip; the first segment 11 or 9 characters or the second 11; `ghp_` removed or 21 characters; `sig=` 19 characters; the old pattern restored (93 failures, timing included); a quadratic private key header (timing on `private-key-header-then-capitals`, 124 s). **3 survived**: the first-segment possessive quantifier made greedy, the prefix-skip possessive made greedy, and both. With the look-behind in place the greedy forms are linear too, so the possessives are defence in depth and no test guards them. **3 were not run to a failing test at full size**: the look-behind without `_`, the look-behind without `-` and a cubic pattern added to the module (their timing tests were left out of the run; at full size the check needs about half an hour on the first two and does not finish on the third). Measured at reduced size instead, 8 times the text took 71, 76 and 412 times longer (limit 24) |
| Independent review | The `python-security-reviewer` agent, read-only, given the diff, the earlier versions of the pattern and the claim, and told not to run code | No blocking finding and no counterexample to "nothing the old pattern redacted is left readable" beyond the documented cuts, by reasoning (it could not run anything). It found that the cut was wider than documented (the other keywords and the header) and that the fuzz bound was looser than its wording; both are fixed: the cut is now defined strictly (a new match begins before the old one and ends at the `=` or the space), each kind has its own ceiling at 1.25 times the measurement, the three keywords and the header are pinned, and the wording says "checks", not "guarantees" |
| Lint, format, lockfiles, version | `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `bash scripts/check-lockfiles.sh` (Git Bash), `uv run --frozen python scripts/check-release-version.py` | All exit 0 (run again after `main` at `01bfdfc`, the Terraform evidence change, was merged into the branch): all checks passed; 90 files formatted; the lockfile export matches `uv.lock`; `release version consistent: 0.1.0` |
| Unit, security, acceptance | `uv run --frozen pytest -q --cov=packages --cov=src` | 1431 passed, 45 skipped (`bash and jq are required` in `test_repository_admin_required_checks.py`), 1 deselected (the `azmcp` contract test); coverage 98.22 percent against the 96 percent gate; `redaction.py` 100 percent. Before the merge of `main` the figures were 1062 passed and 97.95 percent |
| Azure MCP 3.0.0 contract | `uv run --frozen pytest tests/contract -q -m azmcp` | 1 passed in 2.9 s (`npx @azure/mcp@3.0.0` over stdio; no Azure call). The engine is not involved |
| Markdown | `npx --no-install markdownlint-cli2` on the changed Markdown files | 0 issues |
| The old `.gitleaksignore` | `git branch -r --contains 3d391fd` after fetching `refs/pull/59/head` | No branch on `origin` contains the commit the file named (only the pull request reference does), so the scheduled secret scan, which checks out branches and tags, does not reach it. The pull request's own `secret-scan` run is the check that the file is not needed |

## Ran for the Terraform state and plan normalisers (ticket #54)

Run on 2026-10-26 on the branch `cc/terraform-evidence-54`: a fresh clone of `main` at `19ca912`; then `main` at `dc1b42c` (the merged pull request 59, the fix for ticket #53) was merged into the branch with a normal merge commit, and the review findings F1 to F5 and F7 to F10 were fixed on top. Windows 11 with PowerShell 7 and Git Bash, Python 3.14.6, uv 0.12.0, Node.js 26.5.0, Terraform 1.16.6 (for the real-document rows only). Nothing reached Azure, a registry or a workflow, and no Terraform provider was downloaded.

| Check | Command | Result |
| --- | --- | --- |
| Documents written by real Terraform | `terraform init`, `plan -out`, `show -json`, `apply`, then a changed input and a second `plan`, on a configuration of the built-in `terraform_data` resource (sensitive input, `count`, `for_each`, a child module); a third configuration with a map and a list that hold a value known only after apply (`timestamp()`); no provider, no network, no Azure | A version 4 state and three `format_version` 1.2 plans. Identifiers were replaced by placeholders and the four files are `samples/terraform/terraform-data.*.json`. A second plan after the apply lists every resource in `resource_changes` (six `no-op`, one `update`), which is why the plan reader treats `resource_changes` as complete. The third plan shows that Terraform leaves an unknown map entry out of `after` and records it only in `after_unknown` (`after.input == {"a": "x"}`, `after_unknown.input == {"b": true}`), and keeps an unknown list element as `null`. All four documents are read; the markers Terraform wrote (`sensitive_attributes`, `after_sensitive`) withhold the values they mark |
| Attribute names | The azurerm documentation (`website/docs/r/<type>.html.markdown` at the tags v3.117.1, v4.81.0 and v5.11.0 of hashicorp/terraform-provider-azurerm), fetched with `gh api` | Every attribute the table reads was found for its type. The one that differs between majors is the storage account's public network access (`public_network_access_enabled`, a boolean, in 3.x and 4.x; `public_network_access`, text, in 5.x), so both are read. Documentation, not an observed state: see "Did not run" |
| Unit and ingestion tests | `uv run --frozen pytest packages/cloud-crawler-core/tests` | 692 passed in the engine package (the new files: `test_terraform_normalize.py`, `test_terraform_ingest.py`, `test_not_carried.py`, `test_terraform_type_table.py`, `test_terraform_unknown_values.py`, `test_terraform_limits.py`, `test_plan_evidence_never_wins.py`; and new cases in `test_not_carried.py`). Every table type is read, every refusal and bound has a case, hostile type names and one 8 million character value are read in time proportional to their length (ratio 6.9 to 7.4 for 8 times the text, limit 24) |
| Acceptance, the sample estate | `uv run --frozen pytest tests/acceptance/test_acceptance_terraform.py`, in-process and over streamable HTTP, for `tf-state` and `tf-plan` | 4 passed. State, wave-one decision: 30 supported, 5 contradicted, 4 unknown, 39 not applicable, score 82.3, coverage 0.897 (the Resource Graph export: 32, 7, 0, 39, 77.0, 1.0). The only differences from the Resource Graph golden are the four private endpoint claims, `unknown` with `properties.privateEndpointConnections` named. Zone-redundancy decision: identical to the export (3 supported, 2 contradicted, 8 not applicable, score 60.0). Plan: the same, plus the storage account it creates flagged `contradicted` for its LRS SKU and the public address with tags only known after apply `unknown` for the tag claim; the key vault it destroys is not judged |
| The two plan routes agree | `test_the_sample_plan_gives_the_same_rows_as_its_planned_values` | The rows from `resource_changes` equal the rows from `planned_values` alone, apart from the fields the second route cannot tell (it lists tags, identity and zones as not carried, and the test asserts that); the plan's rows equal the state's for every resource that exists |
| Mutation checks | A script that rewrote the source in 53 ways and ran the engine tests and the acceptance test (`-x`, one mutant at a time, the file restored after each) | 52 killed on the first run, 1 survived: the plan action label was capped by a redundant second condition (`len(actions) <= MAX_ACTIONS`), so removing it changed nothing. The redundant clause was removed and the mutant now removes the cap itself: killed by `test_a_plan_entry_with_very_many_actions_is_counted_under_one_short_label`. The other 52 were not run again after that one-line simplification; the whole suite was (below). Killed: sensitive masks ignored, each way a mask can fail to fit ignored, unreadable markers ignored, ancestor markers ignored, the raw document stored, normalising before redaction, the bounds check removed from ingest and from each parser, the row limit loosened or not counting node pools, the hash guard re-raising, the action label and the address fallback uncapped, an unplaceable node pool poisoning clusters one by one again or poisoning nothing, any provider accepted (state and plan), a destroyed or deposed object read, data sources read, the declared subscription ignored, the version checks removed, `after_unknown` never read, the planned values route no longer partial, an unknown identity never noticed or a computed `principal_id` counting, an unknown zone ignored, claim and decision tag selectors ignoring `notCarried`, undecided rows never reaching the claims, `markersAbsent` not counted, a plan row replacing an observed row, findings citing every record again, a plan closing a contradiction as fixed, a plan bringing in a resource an observed row put out of scope, a table type dropped or renamed, a database not taking its server's location, zones unsorted, locations not normalised, `resource_changes` ignored, address rows typed as resources, unmapped names unfiltered |
| Lint, format, lockfiles, version | `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `bash scripts/check-lockfiles.sh` (Git Bash), `python scripts/check-release-version.py` | All checks passed; 88 files already formatted; the lockfile export matches `uv.lock`; `release version consistent: 0.1.0` (no version changed) |
| Unit, security, acceptance | `uv run --frozen pytest -q --cov=packages --cov=src` | 1153 passed, 45 skipped (`bash and jq are required` in `test_repository_admin_required_checks.py`), 1 deselected (the `azmcp` contract test); coverage 98.22 percent against the 96 percent gate. `main` (with pull request 59) had 784 passed, so this change adds 369 tests |
| Azure MCP 3.0.0 contract | `uv run --frozen pytest tests/contract -q -m azmcp` | 1 passed in 4.0 s (`npx @azure/mcp@3.0.0` over stdio; no Azure call). The engine is not involved; it was run because the ticket asks for the contract tests to stay green |
| Markdown | `npx markdownlint-cli2@0.18.1` on `CHANGELOG.md`, `VALIDATION.md`, `README.md`, the engine and samples READMEs, `docs/known-limitations.md`, `docs/product-overview.md` and ADR 0005 | 0 errors in 9 files (the list above plus `docs/configuration.md`) |
| The type table is a contract | `packages/cloud-crawler-core/tests/snapshots/terraform-type-table.json` and `test_terraform_type_table.py` | 31 Terraform types to 25 Azure types, one line each, plus a 32nd type that is not a row: `azurerm_kubernetes_cluster_node_pool`, which joins its cluster. A line cannot be renamed or dropped without a failing test, and every Azure type a wave-one detector reads has a Terraform type (no exemptions) |

### Review findings on pull request 60: each reproduced before the fix

Each row ran on the branch before the fix (a script, or the new test against the unfixed source) and again after it. Timing rows are ratios between two sizes, or repeated runs, because one number depends on the machine.

| Finding | Before the fix (executed) | After the fix (executed) |
| --- | --- | --- |
| F1: a plan hides what it does not know | A plan whose `tags` map lacks an entry that is only known after apply gave `row.tags == {"env": "prod"}` and `notCarried == []`; the tag claims `exists`, `neq`, `absent` and `eq` on the missing tag answered contradicted, supported, supported and contradicted (false answers) | `notCarried == ["tags"]`; the same four claims answer `unknown` ("the evidence behind this resource does not carry its tags"). Unknown identity (the block, an element or its `type`) and unknown zones do the same. On the `planned_values` route, which has no unknown marker at all, tags, identity and zones are always not carried. Deliberate narrowing, see the pull request: an identity block's computed `principal_id` and `tenant_id` are unknown on every create and do not count |
| F2: unplaceable node pools cost clusters times pools | 5,000 clusters and 160,000 node pools (3.15 MiB): 10.05 s (1,000 clusters 1.42 s, 2,500 clusters 2.92 s). The new scaling test measured 35.2 times slower for 8 times the clusters and 8 times the pools (limit 24; linear 8 to 14, quadratic 55 to 64) | The same scaling test measures 8.2 to 8.3. Node pools now count against `max_rows` together with the rows, so the 160,000-pool document is refused at the default limit with `too_many_rows` ("more than 10000 resources and node pools") |
| F3: the ingest path with hostile text | A tag value of repeated `eyJ` through `ingest` for `tf-state` and `tf-plan`, with the redaction module as it was on `19ca912` (before pull request 59): 53.0 and 55.3 times slower for 8 times the text (limit 24) | On `main` with pull request 59: 5.3 to 7.3 times. The test stays; the follow-up that keeps a token glued to a preceding word character fully redacted is a separate pull request, and ADR 0005 says so |
| F4: a plan replaced an observed row and closed its contradiction | The Resource Graph export (database not zone redundant) gave `contradicted` with 2 open contradictions; adding a plan that would make it zone redundant gave `supported`, 1 open contradiction and the resolution `fixed` | The same sequence stays `contradicted` with 2 open contradictions and no `fixed`; the finding cites the export. A later plan still replaces an earlier plan, a state still replaces an earlier export, an observed row replaces a plan row whatever the order, and a plan cannot bring a resource back into scope that an observed row put out |
| F5: tag selectors on tags that are not carried | A claim selector with tags was not applicable to such a row, and a decision scope with tags dropped it silently | The claim answers `unknown` with the reason; a scope with tags leaves the row `unknown` instead of out of scope. The type, subscription and name parts of a selector still decide first |
| F7: a document with no sensitivity markers | Not countable: a state without `sensitive_attributes` or a plan without `after_sensitive` read as if nothing were sensitive, and nothing said so | The summary has `markersAbsent`, the number of instances without markers (a present, empty mask is not counted); three tests |
| F8: text taken from the document into labels | The address of a plan entry without one and the action label were built from uncapped text (three tests failed on the unfixed source) | Pieces are capped (`MAX_NAME`, `MAX_ACTIONS`); a plan entry with very many actions is counted under one short label |
| F9: values JSON cannot carry | `NaN`, `Infinity`, a 5,000-digit integer and a lone surrogate sent to `ingest(kind="tf-state")` ended in a plain `ValueError` or `UnicodeEncodeError` (12 of the new tests failed on the unfixed source) | `invalid_request`: "the document holds a value that JSON cannot carry", without the value; the other kinds keep their behaviour |
| F10: a saved plan or state could be committed | `*.tfplan.json` was not ignored: 3 of the 10 cases of `tests/security/test_state_files_stay_out.py` failed | `.gitignore` gains `*.tfstate.json` and `*.tfplan.json`; 10 of 10 pass. The sample fixtures are named `*.state.json` and `*.plan.json` and stay tracked |
| Docs nit | The ADR and the changelog said "32 azurerm types" | ADR 0005, the changelog and the known limitations say 31 azurerm types and a 32nd, the node pool, which joins its cluster |

Fifty-one of the new regression tests failed on the unfixed source (counted before the fixes, across `test_terraform_unknown_values.py`, `test_terraform_limits.py`, `test_plan_evidence_never_wins.py` and `test_state_files_stay_out.py`); all pass now.

### CodeRabbit threads on pull request 60

Three review threads that were not in the first list of findings, then two more raised by the review of the second commit. Each was reproduced first (the new test against the unfixed source), then fixed on top of the earlier commits with a normal commit.

| Thread | Before the fix (executed) | After the fix |
| --- | --- | --- |
| [`docs/configuration.md`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/60#discussion_r4376872886): `CC_MAX_ROWS` is not a limit on every resource | The table said "the most resources one Resource Graph export or one Terraform state or plan may give". A document with more unsupported resources than the limit is read without error (the engine counts mapped rows and folded node pools only) | The table says the limit is on mapped resource rows and folded node pools added together for a state or plan, and that other types and data sources do not count. A documentation change; no test |
| [`resources_of`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/60#discussion_r4376872896): a record that holds the unread document | A `tf-state` record whose payload is the redacted document (what an older engine stored) made `resources_of` raise a pydantic `ValidationError` ("id: Field required; mode: Extra inputs are not permitted"), and with it any drift evaluation that included the record. A plan document has no `resources` key and already gave no rows | `resources_of` returns no rows for a Terraform record without the `terraform` summary. 3 new tests (state, plan, and a decision evaluated over a ledger that holds such a record and a current one: same findings as the current one alone). The ledger is in memory, so such a record exists only if a ledger outlives an engine upgrade; the guard is cheap |
| [`terraform_types.py`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/60#discussion_r4376872907): an empty `zone` string | A VM with `zone: ""` gave `zones == [""]` and did not list `zones` as not carried. The same held for a blank name in a `zones` list. 16 of the 17 new cases failed on the unfixed source (the 17th checks that real zones still read) | A blank zone (empty or whitespace only) is not a zone and is not "no zone": the row lists `zones` as not carried and the zone claims answer `unknown`. This is the safe direction. A VM with `zone: null` is still "no zone". 17 new cases, in both a state and a plan, for both VM types, a public address and a scale set |
| [`drift.py`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/60#discussion_r4377361033): an observed row that cannot be placed in a tag scope | A decision scope with a tag selector, a state whose tags are marked sensitive (its row is neither in nor out of the scope) and a plan row of the same resource with known tags: the plan row was evaluated and the finding cited the plan (`supported` or `contradicted` on what Terraform would build) where the answer is `unknown`. Both orders of the two records failed | The observed row that cannot be placed also removes the plan row, so the answer is `unknown` and cites the state, in both orders. A plan row on its own in such a scope is still judged (new test). 3 new tests (2 failed on the unfixed source) |
| [`ledger.py`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/60#discussion_r4377361077): a citation the ledger does not hold | A hand-built `supported` finding that cites only an id the ledger has no record of closed the open contradiction as `fixed`, because none of the cited records could be looked up, so none of them was seen to be a plan | A finding whose citations cannot all be resolved no longer closes a contradiction. A citation to a held observed record still closes it. 1 new test (it failed on the unfixed source). The engine itself always cites records it was given, so this guards hand-built results |

Six more mutants for the first three threads (the guard removed, the guard for plans only, a blank zone accepted with and without the whitespace test, the VM zone and the zone lists not using the new check): 6 of 6 killed (2, 2, 12, 16, 8 and 8 tests failed). Four more for the last two threads (the undecided rule removed or switched off, the unresolved-citation check removed or weakened): 4 of 4 killed (2, 2, 1 and 1 tests failed). 26 tests were added in all for the threads (1127 to 1153 passed in the full run); 21 of them failed on the unfixed source and the other 5 guard behaviour that already held (a plan-shaped record, the real-zones check, a plan row alone in a tag scope, another observed row in scope deciding the resource, and a finding that cites nothing still closing a contradiction). The last two were added after CodeRabbit asked the ADR to say where the new rules stop; the ADR, the changelog and the known limitations now say it.

### Evidence runs for the review

| Run | What was done | Result |
| --- | --- | --- |
| (a) Canary values | A script built a state and a plan with unique marker strings in values Terraform marks sensitive (a tag value, a whole tags map, a group, a nested value, an index step, the SKU, unreadable markers, a mask that does not fit), in attributes the table never reads (a mapped type and an unmapped type) and in unmarked tags; it ingested each and searched the stored record and every refusal message | Every marked canary and every never-mapped canary is absent from the stored record (11 of 11); the unmarked tag key and value are stored as given (2 of 2, as designed); none of the 4 refusals (wrong version, resource not an object, instances not a list, too many rows) holds a canary in its message; the state summary reports 6 marked values and 2 unreadable instances and the plan summary 3 marked values; a plan row with a mismatched mask lists `tags` and `identity` as not carried and has no tags |
| (b) Three mutation spot-checks | Remove `check_json_bounds` from `ingest()`; flip the final `return True` of `_child_mask`; remove `if withheld:` in `common_fields`; run the engine tests and the acceptance test after each | Each mutant fails 2 tests and 668 pass: the first the deep-document tests for `tf-state` and `tf-plan` (50,000 levels); the second `test_a_mask_that_does_not_fit_the_value_withholds_it` (two cases); the third `test_a_sensitive_tag_value_keeps_the_tag_but_withholds_the_answer_about_tags` and `test_a_plans_after_sensitive_mirror_withholds_the_same_values`. The tree was clean again after each |
| (c) Depth at the HTTP door | A script posted `evidence_ingest` over streamable HTTP with documents nested 50 to 100,000 levels, for an Azure export and for `tf-state` | The HTTP parser itself stops at about 250 levels (HTTP 400, "recursion limit exceeded"), for an Azure export and for a state alike. Between 100 and 250 levels a Terraform state is refused by the engine with `too_large` ("nested deeper than 100 levels"); below 100 levels the engine's bound does not apply. In process (no HTTP door), a 5,000-level document is refused with `too_large` for `tf-state` and `tf-plan`, but an Azure export of that depth still ends in a `RecursionError`: that is how the Azure export kind behaved before this change and it is not changed here, because the HTTP door stops it first. The new test covers 50,000 levels for both Terraform kinds |

## Ran for the dependency catch-up and the Dependabot lockfile workflow (ADR 0006)

Run on 2026-11-04 on the branch `claude/inspiring-tesla-t1lm9k` from `main` at `b8a238f`, in a Linux cloud session with
Python 3.14.6 (uv-managed), uv 0.11.32 (the version the workflows install) and Node.js for the contract test. Nothing
reached Azure, a registry or a workflow from the session.

| Check | Command | Result |
| --- | --- | --- |
| The three version moves and nothing else | `uv lock --upgrade-package pydantic --upgrade-package pydantic-core --upgrade-package sse-starlette` after the `pyproject.toml` pin | `pydantic` 2.14.1 → 2.14.2, `pydantic-core` 2.50.1 → 2.50.2, `sse-starlette` 3.5.0 → 3.6.0; 70 packages resolved |
| Lint, format, lockfile export, release version | `uv run ruff check . && uv run ruff format --check . && bash scripts/check-lockfiles.sh && uv run python scripts/check-release-version.py` | All checks passed; 90 files formatted; the export matches `uv.lock`; release version consistent: 0.1.1 |
| Unit, security, acceptance | `uv run pytest -q --cov=packages --cov=src --cov-fail-under=96` | 1481 passed, 1 deselected (the `azmcp` contract test); coverage 98.22 percent |
| Azure MCP 3.0.0 contract | `uv run pytest tests/contract -q -m azmcp` | 1 passed |
| Known vulnerabilities | `uv run pip-audit -r requirements.lock.txt --strict` | No known vulnerabilities found |
| Workflow rules | `uv run pytest tests/unit/test_workflows.py -q` | 59 passed, three of them new for `dependabot-lockfiles.yml`. Mutations, each made the new rule test fail: the export step replaced by `uv sync --frozen`; the job given `contents: write`; the push given `github.token` instead of the App's token |
| Workflow syntax and security | `actionlint` (actionlint-py, with `ubuntu-26.04` declared as a known label because its bundled list predates it), `zizmor --offline .github/workflows/`, `shellcheck` on both lockfile scripts | actionlint and shellcheck clean. zizmor: no finding on `dependabot-lockfiles.yml` after `github.actor` was replaced by the pull request's author and a commit-author check (it had flagged `bot-conditions`, high); one pre-existing low `self-repository` note on `rehearse-self-merging-pr.yml`, unchanged |

## Did not run

| Check | Why | Where it runs |
| --- | --- | --- |
| `dependabot-lockfiles.yml` on GitHub (ADR 0006) | It runs only on a pull request Dependabot opens, and it needs the HCW Main Admin GitHub App installed here and its two Dependabot secrets, which the owner has not set up yet. Not observed: that a Dependabot-started run reads the Dependabot secrets, that the App's token pushes to the Dependabot branch, and that this push starts the required checks | Dependabot's next weekly `uv` pull request (Mondays 06:00 UTC) after the owner's setup in ADR 0006. It worked when the pull request shows the commit "Regenerate requirements.lock.txt from uv.lock (make lock)" and the six required checks ran on it by themselves |
| A Terraform state or plan written by the azurerm provider | No Azure access and no provider was downloaded in the session (running a plan with the provider would authenticate against Azure). The fixtures in `samples/terraform/` are written by hand in the documented shape of the provider's resources; only the structure of the documents (including `after_unknown` and the sensitivity markers) was observed, from real Terraform output of the built-in `terraform_data` resource. Not observed for the provider: the shape of a plan's `identity` block when its computed `principal_id` is unknown (the rule that this alone does not make the identity unknown comes from the provider documentation), and the `after_unknown` of a real azurerm tag map | The owner's first `terraform show -json` or `terraform state pull` of a real estate through `evidence_ingest`; the attributes that differ (an unmapped name reads as `unknown`) show up in the evidence record's `unmapped` and `notCarried` counts |
| GitHub Pages deployment (`configure-pages`, `upload-pages-artifact`, `deploy-pages`, the `github-pages` environment) and the public site address | Pages is not enabled and the deploy job is off until the repository variable `PAGES_ENABLED` is `true`; a pull request never deploys | The first run after the owner follows the README section "The documentation site". The `pages-build` job runs on the pull request |
| External links on the site (https addresses inside the Markdown) | The check is offline and resolves internal links only | Not run anywhere; a link checker over the live site is the follow-up once it is public |
| Entra sign-in beyond the 2026-10-26 sandbox run (the run itself is under "Ran for the real-tenant sign-in check") | The run used one demo directory, a laptop on plain HTTP over loopback and a delegated (signed-in person) token. So these were not observed: TLS ingress or Container Apps, and `CC_ALLOWED_HOSTS` behind a public host name; a service token from an application permission; the case "a user who is not assigned cannot get a token", because "Assignment required?" on the enterprise application was not turned on; an expired token; a token from another tenant; signing-key rotation (the key cache); the audience form `api://<app id>` and the version 1.0 `iss` form (the valid token was version 2.0 and carried the bare client id, and no version 1.0 token for this API was seen); and the `idtyp` claim, which the run did not report. No other tenant or subscription was used, so nothing here says anything about production | A further sandbox run that adds these cases, or the owner's first deployment with `CC_AUTH_MODE=entra` behind TLS |
| The image scan on a GitHub runner | The scan was run on Docker Desktop on Windows, and no workflow was started here. A runner differs in how bind-mounted folders are owned (the script runs Trivy as the runner's own user id) and in the Trivy database mirror it can reach | The first run is the pull request that adds `image-scan.yml` (its trigger covers its own files) and then the Monday schedule; the owner can also use **Run workflow**. If it fails on a permission error, the script's `--user` and cache folder are the place to look |
| Container registry path for Azure MCP (`azure-sdk/azure-mcp` versus `azure-mcp`) | No registry read; not needed by this slice (no Azure MCP container yet) | ADR 0001 step 1, at the first derived-image build |
| Gitleaks, CodeQL, dependency review | GitHub-hosted | `security.yml`, `codeql.yml`, `dependency-review.yml`. `security` and CodeQL passed on `main` at `ae2f271`; dependency review passed on pull request 23 |
| The release itself: `publish-core.yml` building, attesting (`actions/attest`), `gh attestation verify` with `--signer-workflow`, `--source-ref` and `--source-digest`, `scripts/release-publish.py` creating the draft, re-reading it by id, checking it and publishing it with `GITHUB_TOKEN`, `uv publish` | The pipeline has never run, and nothing here can run a workflow that is not on `main`. What was checked: the file by `actionlint`, `yamllint` and `zizmor`; the rules by `tests/unit/test_workflows.py`; the draft, check and publish steps and the attestation commands against a fake `gh` (`tests/unit/test_release_publish.py`), so the logic is tested but the real GitHub responses are not; `scripts/pre-tag-check.py` against a fake `gh`; the build, wheel check and SBOM by running the same commands; the guard by its tests; and each gate by mutation. `gh attestation verify --help` (gh 2.102.0) lists the three flags used. Not checked: that the `release` job works with `GITHUB_TOKEN` at all (draft creation with files, the release list with drafts, the publish `PATCH`, the asset fields `state` and `digest`), including GitHub's rule that a token without workflow permission cannot create or change a release whose target commit modifies `.github/workflows/` relative to the default branch ([documentation](https://docs.github.com/en/rest/releases/releases)); that GitHub accepts the `attest` job's permissions (`artifact-metadata` is not granted because `actions/attest` documents it only for the storage record that needs `push-to-registry`); that the certificate's source ref, source digest and signer workflow are what the script expects for a tag push; that the `gh` on the `ubuntu-26.04` runner has the flags used; that `actions/download-artifact` v8 reads what `actions/upload-artifact` v7 wrote; that the tag filter `v[0-9]+.[0-9]+.[0-9]+` behaves on GitHub as the documentation says (modelled in a test, not run on GitHub); that a tag created by the owner starts the workflow; the SBOM-versus-predicate comparison described in the README; and that the draft/publish flow behaves the same if immutable releases are ever turned on (they are off: `gh api repos/saulpatinojr/HCW-CloudCrawler_App/immutable-releases` answered `enabled: false` on 2026-10-25) | First the dry run with `-f attest=true` (README, "Release steps", step 2), then `scripts/pre-tag-check.py`, then the tag `v0.1.0`. The `release` job is the one part no dry run can exercise; if it fails, nothing is public and the README says how to publish by hand. No tag or release exists yet (checked on 2026-10-25); ticket #7 tracks it |
| The stdio host against a live Azure MCP Server with a signed-in credential | No Azure credential in the authoring session; the contract test proves only `initialize` and `tools/list` | The owner's `make run-stdio` after `az login`; the integration job of the roadmap |
| The recorded results against a live capture | No Azure access; the recordings were written by hand to the 3.0.0 result records read from the `release/azure/3.x` source on 2026-10-21 (`RecommendationListResult`, `PolicyAssignmentListCommandResult`, `SubscriptionListCommandResult`, the Group `Result`), with fictional values | The first live run replaces them with captured results of the fictional lab estate |
| The redaction fix on a GitHub runner and in the lab edition | The timing ratios above were measured on Windows 11; no workflow was started from the authoring session, and the lab edition (`HCW-CloudCrawler_AddOn`) was not built against the new engine | The pull request's checks (`lint`, `test`, `contract`, `pip-audit`, `secret-scan`, `image`) run the engine on `ubuntu-26.04`; the lab edition is checked when it adopts the next engine release |

## Known limitations of this slice

- Terraform state and plan evidence (ticket #54, ADR 0005) is read for 31 azurerm resource types (and the node pool, which
  joins its cluster) and says only what the document says: private endpoints (a separate resource), data sources, other providers, the `terraform show -json` form of a
  state and resources managed in another state are not read, and the plan route describes what Terraform would build. See
  "Terraform state and plan" in `docs/known-limitations.md`.
- Fifteen detectors and eighteen tools (nineteen with a host); the ledger is in memory unless a place to keep it is
  set, and is not partitioned by tenant or session. The `cost-ceiling` detector and
  `cost_estimate_attach` are not in this slice.
- The Azure MCP host can call a hosted server over HTTP under a managed identity (`CC_AZMCP_MODE=http`, ADR 0008),
  but that route has **never met real Azure**: no token was asked from a real managed identity, no token was accepted
  by a real Azure MCP Server, no Azure call was made and the container image was never run (see "Ran for the hosted
  Azure MCP connection" below). Nothing deploys the second container or the identities yet. The on-behalf-of route (a
  person's own token forwarded to Azure) is not implemented; `azureConnectivity` never reports `obo`.
- The observation detectors ignore tag selectors (Advisor and policy rows carry no tags) and match the claim's
  `resourceTypes` against the recommendation's impacted type; a record whose rows all lie outside the decision's
  scope says nothing about it and the claim answers `unknown`. The caller class in `meta.caller` is declared here and enforced by the website's orchestrator, as
  the proposal says; this server checks only that a human-class call names an actor.
- The detectors read what a Resource Graph export carries, and the property names were taken from the Resource Graph
  schema on 2026-10-21 without a live query (no Azure access in the authoring session). A property an export omits
  (private endpoint connections on types where Resource Graph does not project them, `publicNetworkAccess` on older
  storage accounts) answers `unknown` with the property named, never a verdict.
- A single virtual machine row answers `unknown` for zone redundancy. The design's `instanceSet` claim parameter
  (VMs sharing a tag value form the set, supported when the set spans two or more zones) needs a set-level reader
  that this slice does not have; the reading says so.
- Resource Graph exports carry no diagnostic settings, locks or sub-resource encryption state; claims on those stay
  `unknown` until the App edition's collectors exist.
- `/api/health` reports `azureConnectivity: not-configured` unless `CC_AZMCP_MODE` names a host. With `http` it
  reports `http-managed-identity`, which states the configuration and is not a live check of the server.
- Redaction (`_SECRET_SHAPED`) covers the secret shapes it knows and no others. Of a private key it replaces the header line only; `redact_payload` scans text values only. A match stops at the end of the second segment of a token, so the signature of a three-part token stays readable (unchanged), and a key value (`AccountKey=`, `SharedAccessKey=`, `sig=`) that runs straight into a token swallows the token's first segment (unchanged). When two secrets touch with no separator the match boundaries can differ from the pattern before ticket #53: a token whose second segment runs straight into a keyword (`<token>.<segment>AccountKey=<value>`, the same with `SharedAccessKey=`, `sig=` and the private key header) leaves the value readable, where the old pattern did the same unless a `ghp_` match pre-empted the token. `test_redaction_secret_shaped.py` counts such cases in a seeded fuzz (27 in 300,000) and sets ceilings; it is a sample, not a proof. The plain-words version is on the Known limitations page.
- Sign-in is **off by default**, and that is decided (owner, 2026-10-25, ADR 0004 "Owner decisions"). With `CC_AUTH_MODE=off`, `/api` and `/mcp` accept requests without any sign-in and the
  human-only tools only require a non-empty `actorId`; that is for a trusted lab network only (the README says so). Since the amendment of
  2026-10-26 the appliance **refuses to start** (exit 3) with sign-in off on a non-loopback address, unless
  `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true` is set on purpose (then one `warning` line). The container image binds `0.0.0.0` and does not set
  the opt-out, so it needs sign-in on or the opt-out added by whoever runs it. The owner ran the README's real-tenant runbook on
  2026-10-26 (see "Ran for the real-tenant sign-in check"), and [ticket #8](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/8)
  was closed as completed that day.
- Entra sign-in (ADR 0004) was **checked once against a real Entra tenant**, the owner's demo directory, on 2026-10-26: all seven
  calls of the runbook, the person check, the start-up refusal and the role gate answered as written, and a real version 2.0 token
  carried the `iss` (`https://login.microsoftonline.com/<tenant>/v2.0`), `aud` (the bare client id), `scp` (`access_as_user`) and
  `roles` (`CloudCrawler.Access`) values the checks assume. Still **not verified**: the version 1.0 `iss` form and the
  `api://<app id>` audience form (the setting takes both, but no version 1.0 token for this API was seen); the `idtyp` claim (the run
  did not report it); and the cases listed under "Did not run": TLS ingress or Container Apps behind a public host name, a service
  token from an application permission, an unassigned user when "Assignment required?" is on, an expired token, a token from
  another tenant, and signing-key rotation. Only the demo directory was used, so this says nothing about production. The `503`
  answer when the key set cannot be fetched is intended (owner decision, 2026-10-25), not a gap.
- Entra sign-in does not yet include: an allow-list of client applications (who can obtain a token is controlled in Entra by
  "Assignment required"); a per-tool permission model (since 2026-10-26 `CC_AUTH_REQUIRED_ROLES` adds one optional app-role gate for the whole
  service, empty by default, so by default any valid token for the tenant and audience can read, ingest, propose and evaluate); sovereign clouds (the public authority `login.microsoftonline.com` and
  `sts.windows.net` are fixed in `security/entra.py`); revocation (a stolen token works until it expires, as with any access
  token); token binding or proof-of-possession; rate limiting of failed sign-ins. A person's delegated token proves consent,
  not attention: an on-behalf-of service holding a person's token acts as that person.
- The tool schemas of `adr_accept`, `review_decide` and `collection_run_azure` now mark `actorId` optional (additive; the
  engine is unchanged). With sign-in off an empty `actorId` is still refused.
- The in-memory ledger is shared by everyone who can sign in; it is not partitioned by tenant, user or session yet, so a
  second tenant must not share one appliance.
- The labels of `.github/labels.json` and Discussions were not set up when the repository was created (`--skip-github`);
  whether that has been done since was not checked. The issue forms name labels (`needs-triage`, `architecture`,
  `decision`) that the repository did not have when last listed on 2026-10-25, and GitHub ignores a label that does not
  exist. `labels.json` still defines two labels (`finops-finding`, `terraform`) that no form or workflow uses.

## Ran for the base image move to python:3.14.10-slim-trixie

Run on 2026-11-07 on the branch `images/python-3.14.10-trixie`, from `main` at `82713e8`, on Linux with Python 3.14.6
(the repository's pin) and uv 0.11.32. The change moves `infrastructure/docker/versions.env` and both `FROM` lines of the
Dockerfile from `python:3.14.8-slim-trixie@sha256:a2b82f3c...` to
`python:3.14.10-slim-trixie@sha256:af8a5aa14780025dbfbcfbc81bd8a91ebd87711dd5b0f48ed71090949dd7cb1d`. Nothing reached
Azure or a registry other than the read below.

| Check | Command | Result |
| --- | --- | --- |
| Base image digest | Docker Hub tag API, `GET hub.docker.com/v2/namespaces/library/repositories/python/tags/<tag>` for `3.14.10-slim-trixie`, `3.14-slim-trixie` and `3.14.11-slim-trixie` | `3.14.10-slim-trixie` and `3.14-slim-trixie` both report `sha256:af8a5aa1...7cb1d` (last updated 2026-11-05); `3.14.11-slim-trixie` answers 404 |
| Dependency resolution | `uv sync --all-packages` | 70 packages resolved, 67 checked |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 90 files formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | `uv run pytest -q --cov=packages --cov=src` | 1481 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate |

Not run in this session: the image build (`docker build -f infrastructure/docker/Dockerfile ...`), the `ci.yml` `image`
job's checks, hadolint and `bash scripts/scan-image.sh`, because this session has no Docker. `image-scan.yml` runs on
the pull request because it changes `infrastructure/docker/**`; its result is the first scan of the new base, and the
entries of `.trivyignore.yaml` (taken against the 3.14.8 image on Debian 13.7) are re-read against it there. Nothing in
CI compares `versions.env` with the `FROM` lines, so the two were compared by eye and with `grep`.

## Ran for the base image pin check (`scripts/check-versions.sh`)

Run on 2026-11-07 on the branch `ci/base-pin-consistency`, from `main`, on Linux with Python 3.14.6 and uv 0.11.32.
The change adds `scripts/check-versions.sh` (ported from the Cloud Assessor App), runs it in `ci.yml`'s `lint` job and
in `make lint`, and adds `tests/unit/test_check_versions.py`. Nothing reached Azure or a registry.

| Check | Command | Result |
| --- | --- | --- |
| The new check on the real files | `bash scripts/check-versions.sh` | Exit 0; two `ok FROM python:3.14.10-slim-trixie@sha256:af8a5aa1...7cb1d` lines, one per `FROM` |
| The new tests | `uv run pytest -q tests/unit/test_check_versions.py` | 20 passed: the real files pass, an earlier-stage `FROM` passes, a `--platform` flag before the pinned image passes, and a `FROM` line inside a heredoc is ignored; `<<EOF` inside quotes or a comment, and `<<<`, open no heredoc, so a `FROM` after them is still checked; a heredoc that never closes fails; a `FROM` with a different digest, a `FROM` with a different tag, an unpinned `from`/indented `From`/`FROM --platform=...`, a `FROM` after a heredoc, a `PYTHON_VERSION` the tag does not carry, a digest that is not `sha256:<64 hex>` (including 64 non-hex characters) and a Dockerfile with no `FROM` each fail |
| Dependency resolution | `uv sync --all-packages` | 70 packages resolved, 67 checked |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 91 files already formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | `uv run pytest -q --cov=packages --cov=src` | 1501 passed, 1 deselected; coverage 98 percent against the 96 percent gate |
| Documentation site links | `uv run python scripts/build-pages.py` | Exit 0 |

Not run in this session: `actionlint` and `zizmor` on the changed `ci.yml` (this session cannot download the linters;
the change adds one `run:` step with no `${{ }}` expression), and the `lint` job itself on GitHub, which runs on the pull
request. The two earlier records above that say nothing in CI compares `versions.env` with the `FROM` lines were true
when they were written and are left as they were.

## Ran for the move to Python 3.15 and Node.js 26

Run on 2026-11-12 on the branch `claude/runtime-floor-1707`, from `main` at `fcba97a`, on Linux with CPython 3.15.2
(installed with uv 0.13.8, because uv 0.11.32 offers only `3.15.0b4` for download; uv 0.11.32 then found it and did
every step below), uv 0.11.32 and Node.js 26.13.1 (the official `linux-x64` build from nodejs.org, its sha256 checked
against `SHASUMS256.txt`). The change moves the image base to
`python:3.15.2-slim-trixie@sha256:65a65fc7b30b06cb6df4930fd4650697cb23f4c2698ab81fc87e4b031bc36928`, `.python-version` to
`3.15`, `requires-python` to `>=3.15.1,<3.16`, ruff to `py315`, every workflow's `setup-python` to `3.15` and the
`contract` job's `setup-node` to `26` ([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
Nothing reached Azure. The image was built and scanned with a local Docker engine.

| Check | Command | Result |
| --- | --- | --- |
| Base image digest | Docker Hub tag API, `GET hub.docker.com/v2/namespaces/library/repositories/python/tags/<tag>` for `3.15.2-slim-trixie`, `3.15-slim-trixie` and `3.15.3-slim-trixie` | `3.15.2-slim-trixie` and `3.15-slim-trixie` both report `sha256:65a65fc7...36928` (last updated 2026-11-07); `3.15.3-slim-trixie` answers 404. The same digest is on the `FROM` lines of the Cloud Crawler AddOn and in the website's `lab-image/versions.env` |
| `@azure/mcp` accepts Node.js 26 | `npm view @azure/mcp@3.0.0 engines` | `{ node: '>=22.0.0' }` |
| Lock | `uv lock` (uv 0.11.32) | 70 packages resolved; no package version changed; the Python 3.14 wheels and the `typing-extensions` marker for Python below 3.15 dropped out. The lock's format `revision` is written as 3 by uv 0.11.32 (it was 5, written by Dependabot's newer uv); uv 0.13.8 writes the same lock with `revision = 5` and no other difference |
| Every dependency installs on 3.15 from a wheel | `uv sync --frozen --all-packages` | `Using CPython 3.15.2`; 67 packages installed, and only the two workspace packages were built |
| The image's install set, wheels only | `python3.15 -m pip install --require-hashes --no-deps --only-binary=:all: -r requirements.lock.txt` in a fresh 3.15.2 virtual environment | Exit 0 |
| Known vulnerabilities | `uv run --frozen pip-audit -r requirements.lock.txt --strict` (the `security.yml` `pip-audit` job's command) | `No known vulnerabilities found` |
| Lint and format | `uv run --frozen ruff check . && uv run --frozen ruff format --check .` (ruff 0.17.4, target `py315`) | All checks passed; 91 files already formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Base image pin | `bash scripts/check-versions.sh` | Exit 0; two `ok FROM python:3.15.2-slim-trixie@sha256:65a65fc7...36928` lines |
| Release version | `uv run --frozen python scripts/check-release-version.py` | `release version consistent: 0.1.1` |
| Tests | `uv run --frozen pytest -q --cov=packages --cov=src --cov-report=term-missing --cov-fail-under=96` | 1501 passed, 1 deselected, at commit `5465113` (the runtime move, before the workflow check existed); coverage 98.22 percent against the 96 percent gate. The pull request's later commits add `tests/unit/test_workflow_runtime_setup.py`: 1542 passed at `3fc8396`, 1544 at `408490e` (the count the pull request's description gives), 1558 at `a50d05e` (a set-up step's own `if:`, backtick commands and the version each set-up step asks for: 14 more tests in that file), 1591 at `53aa9ff` (the job-status rule, the patch-level Node.js floor, quoted assignments, setup-uv and the two lockfile steps that run uv through a script: 33 more), and 1632 passed, 1 deselected on the final head, the commit after `53aa9ff` that adds path-qualified interpreters, wrapper options, `case` patterns, `&&`/`||` of status functions and full-match version parsing (41 more) |
| Contract test on Node.js 26 | `uv run --frozen pytest tests/contract -q -m azmcp` with Node.js 26.13.1 first on `PATH` | 1 passed: Azure MCP Server 3.0.0 started through `npx` and its `tools/list` matched the snapshot |
| Documentation site links | `uv run --frozen --group docs python scripts/build-pages.py` | 23 pages built; every internal link and fragment resolves |
| Workflow syntax | `actionlint` 1.7.12 (the `actionlint-py` package) on the five changed workflows, ignoring only its unknown-label message for `ubuntu-26.04` | No findings |
| Workflow rules | `zizmor` 1.31.1 `--offline .github/workflows` | One low finding (`self-repository` in `rehearse-self-merging-pr.yml`), the same on `main`; none in a changed file |
| Image build | `docker build -f infrastructure/docker/Dockerfile ...` | Built from a copy of the Dockerfile that differs in one line only: the `pip install` step reads the session's network proxy certificate through a build secret, which this sandbox needs to reach PyPI. `python --version` in the image prints `Python 3.15.2` |
| The `ci.yml` `image` job's checks, by hand | the same `docker run` and `curl` lines as the job | Refused to start with `AZURE_CLIENT_SECRET`; no `pip`; user id 10001; refused to start unauthenticated on every interface; the lab opt-out answers `/api/health` with `"edition":"appliance"`; with sign-in on, `/api/health` answers `"auth":"entra"` and `/api/nope` without a token answers 401 |
| Image scan | Trivy 0.76.1, by the same digest as `scripts/scan-image.sh`, run by hand with the proxy certificate mounted (the script itself could not download the vulnerability database through the proxy) | Gate (`--ignore-unfixed`, HIGH and CRITICAL, `.trivyignore.yaml`): no findings. Register check: three HIGH findings that `.trivyignore.yaml` does not list and that have no fix yet, `CVE-2026-119373`, `CVE-2026-119374` and `CVE-2026-119379` in `libsqlite3-0` 3.46.1-7+deb13u2. The old base `python:3.14.10-slim-trixie@sha256:af8a5aa1...7cb1d` carries the same three, so they are not new with this change |

Not run in this session: `scripts/scan-image.sh` itself (it stops at the vulnerability database download behind this
sandbox's proxy; `image-scan.yml` runs it on the pull request because the change touches `infrastructure/docker/**`),
hadolint, and the workflows themselves on GitHub, which run on the pull request. The three `libsqlite3-0` findings need
an owner's decision (an entry in `.trivyignore.yaml` with a reason, or waiting for Debian's fix); they were present
before this change.

## Ran for the move to uv 0.13.7

Run on 2026-11-13 on the branch `claude/runtime-followups-1707`, from `main` at `c943687`, on Linux with CPython 3.15.2 and
uv 0.13.7 (installed with `pip install uv==0.13.7` into a scratch virtual environment, with `UV_PYTHON_DOWNLOADS=never`
so uv used the installed 3.15.2). The change moves every workflow's uv from 0.11.32 to 0.13.7, the version
`saulpatinojr/HCW-NetworkEyes_App` uses ([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
Nothing reached Azure.

| Check | Command | Result |
| --- | --- | --- |
| The lock still matches | `uv lock --check`, then `uv lock` and `bash scripts/export-lockfiles.sh` | `Resolved 70 packages`; `uv.lock` (format `revision = 3`) and `requirements.lock.txt` unchanged (`git status` clean for both) |
| Install | `uv sync --all-packages` | Exit 0; only the two workspace packages were rebuilt |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 92 files already formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | `uv run pytest -q --cov=packages --cov=src` | 1632 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. `tests/unit/test_workflow_runtime_setup.py` and `tests/unit/test_workflows.py` alone: 190 passed |
| The release build flag exists in 0.13.7 | `uv build --help` | Lists `--no-create-gitignore`, "Do not create a `.gitignore` file in the output directory" |
| Engine wheel | `uv build --no-create-gitignore --package cloud-crawler-core --out-dir <scratch>/dist` then `python -I scripts/verify-core-wheel.py` on the wheel | `cloud_crawler_core-0.1.1` wheel and sdist built, no `.gitignore` in the output folder; `wheel verified: ... 24 files, requires ['Requires-Dist: pydantic<3,>=2.14']` |
| SBOM | `uv export --locked --quiet --package cloud-crawler-core --no-dev --format cyclonedx1.5 -o <scratch>/sbom.cdx.json`, compared with the same command under uv 0.11.32 | The same five components (`annotated-types` 0.8.0, `pydantic` 2.14.3, `pydantic-core` 2.50.4, `typing-extensions` 4.16.0, `typing-inspection` 0.4.4). uv 0.13.7 adds an `externalReferences` list (each package's download URLs and sha256 hashes) to every component and names itself in `metadata.tools`, so the file is 19,051 bytes instead of 2,281. Nothing in this repository reads the SBOM's structure; `publish-core.yml` only checks that it is not empty and attests it |
| Documentation site links | `uv run --locked --group docs python scripts/build-pages.py` | 23 pages built; every internal link and fragment resolves |
| Workflow syntax | `actionlint` 1.7.12 (the `actionlint-py` package) on the five changed workflows, ignoring only its unknown-label message for `ubuntu-26.04` | No findings |
| Workflow rules | `zizmor` 1.31.1 `--offline .github/workflows` | One low finding (`self-repository` in `rehearse-self-merging-pr.yml`), the same as on `main`; none in a changed file |

Not run in this session: the workflows themselves on GitHub (they run on the pull request), the release workflow's
attestation and publishing jobs, and the image build (no Dockerfile changed: the image installs from
`requirements.lock.txt` with pip and never runs uv).

## Ran for the finished workflow runtime check

Run on 2026-11-13 on the branch `claude/runtime-check-port-1707`, from `main` at `7e40c5a`, on Linux with CPython
3.15.2 and uv 0.13.7 (`UV_PYTHON_DOWNLOADS=never`). The change replaces `tests/unit/test_workflow_runtime_setup.py`
with the finished copy of the check ([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)),
keeping this repository's lists and its check of the composite action under `.github/actions`. Nothing reached Azure.

| Check | Command | Result |
| --- | --- | --- |
| Install | `uv sync --all-packages` | Exit 0 |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 92 files already formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | `uv run pytest -q --cov=packages --cov=src` | 1857 passed, 1 deselected; coverage 98 percent. 356 of them are in `tests/unit/test_workflow_runtime_setup.py` |
| Same logic as the canonical copies | the Python syntax trees of this file and `saulpatinojr/HCW-NetworkEyes_App`'s `tests/security/test_workflow_runtime_setup.py` compared with the lists, docstrings and this repository's composite-action block left out; then 21,840 shared cases (command reading, pipx, conditions) and the 97 workflow files of the nine HCW repositories run through both Python copies, the website's JavaScript copy and the two MigrateOrchestrator copies | Identical; 0 disagreements |
| New findings in this repository | the check over `.github/workflows/*.yml` and `.github/actions/*/action.yml`, with `INDIRECT_RUNTIME` empty, then every script a step calls read one level deep | None found directly; the three `INDIRECT_RUNTIME` entries are still the only steps that start a runtime through a program |

Not run in this session: the workflows themselves on GitHub (they run on the pull request). The composite action
`.github/actions/self-merging-pr` runs only `gh`; adding a `python3` line and an `npx` step to a copy of it made the
check name both steps.

## Ran for round two of the workflow runtime check

Run on 2026-11-13 on the branch `claude/runtime-check-round2-port-1707`, from `main` at `7792ba5`, on Linux with CPython
3.15.2 and uv 0.13.7. The change replaces `tests/unit/test_workflow_runtime_setup.py` with round two of the check, taken
from the canonical Python copy in `saulpatinojr/HCW-NetworkEyes_App` (commit `8ac3118`, with the fourth review round's
fixes, [HCW-NetworkEyes_App#395](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/395)), which the website's
JavaScript copy (merged as `9e2e0dd`,
[HCW-HybridCloudWorks#1719](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1719); issue
[HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)) matches up to those
fixes. It keeps this repository's lists and drops this copy's own check of the composite action under `.github/actions`,
which the shared copy now reads itself. Nothing reached Azure.

| Check | Command | Result |
| --- | --- | --- |
| Install | `uv sync --all-packages` | Exit 0 |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 92 files already formatted |
| Lockfile export | `bash scripts/check-lockfiles.sh` | Exit 0 |
| Tests | `uv run pytest -q --cov=packages --cov=src` | 2200 passed, 1 deselected; coverage 98 percent. 699 of them are in `tests/unit/test_workflow_runtime_setup.py` (356 before) |
| Same logic as the canonical copy | the Python syntax trees of this file and `saulpatinojr/HCW-NetworkEyes_App`'s `tests/security/test_workflow_runtime_setup.py` at `8ac3118` compared with the lists and docstrings left out (the earlier canonical copy, as a control, differs); then the cases and files below run through this copy, the canonical copy, the other four Python ports, the website's JavaScript copy and the MigrateOrchestrator App's | Identical syntax trees. 66,627 cases (23,958 command readings, each with its two shell texts; 42,498 `pipx` cases; 171 condition cases), and the 104 files (100 workflows, 4 composite actions) of the nine HCW repositories cloned here plus two folders of made-up workflows for the new rules (jobs read, unset steps, `pipx` problems, floor problems): 0 disagreements with the canonical Python copy at `8ac3118` and between the five Python ports. The website's JavaScript copy (`9e2e0dd`) and the MigrateOrchestrator App's (`78feda5`) do not have the fourth round's fixes yet: they agree with the canonical copy as it was before them (`62ee0cc`) on every case, and differ from it now exactly on the 3,085 cases those fixes change (28 answers; the rest are how a GitHub expression is written in the shell text) and on the made-up workflow for them; the fixes reach them in their own pull requests |
| New findings in this repository | the check over `.github/workflows/*.yml` and `.github/actions/*/action.yml` compared with the copy on `main`, then each `INDIRECT_RUNTIME` step's own `run:` text read by the new copy | None: the same (empty) findings as before, and none of the three `INDIRECT_RUNTIME` steps is read on its own, so all three stay |

Not run in this session: the workflows themselves on GitHub (they run on the pull request). In a scratch copy of the
CloudAssessor App's `.github` (not this working tree), a step added to its `self-merging-pr` action (the same as this
one but for one action pin) that feeds `python3 x.py` to `bash` through a heredoc was named by the check.

## Ran for the move to uv 0.13.8

Run on 2026-11-13 on the branch `claude/uv-0138-1707`, from `main` at `bd6c1ad`, on Linux with CPython 3.15.2 and
uv 0.13.8 (installed with `pip install uv==0.13.8` into a scratch virtual environment, with `UV_PYTHON_DOWNLOADS=never`
so uv used the installed 3.15.2). The change moves every workflow's uv from 0.13.7 to 0.13.8, a bug-fix release with no
change to the lock format ([release notes](https://github.com/astral-sh/uv/blob/0.13.8/CHANGELOG.md);
[HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). Nothing reached
Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| The pinned uv is the one on PyPI | yes | `pip download --no-deps --only-binary=:all: --platform manylinux_2_17_x86_64 uv==0.13.8` | `uv-0.13.8-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`, sha256 `e18a57b8b352eb7c8feb317b9f6f533c8f0ad9673fd6cf34bbe3cf1a9f6a8984` |
| The lock still matches | yes | `uv lock --check` | `Resolved 70 packages`, exit 0; `uv.lock` unchanged |
| Install | yes | `uv sync --all-packages` | Exit 0, `Checked 67 packages` |
| Lint and format | yes | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 92 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2200 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate |
| The release build flag exists in 0.13.8 | yes | `uv build --help` | Lists `--no-create-gitignore`, "Do not create a `.gitignore` file in the output directory" |
| Engine wheel, 0.13.7 against 0.13.8 | yes | `uv build --no-create-gitignore --package cloud-crawler-core --out-dir dist` in two scratch copies of `main`, one per uv, then `python -I scripts/verify-core-wheel.py` on each wheel | Both verified (24 files, `Requires-Dist: pydantic<3,>=2.14`), no `.gitignore` in the output folder. Wheel and sdist byte-identical: `cloud_crawler_core-0.1.1-py3-none-any.whl` sha256 `68945ea9b5cb1a61b5016c1d7004798643d91ecef659680452ad45e8c408fd0a`, `cloud_crawler_core-0.1.1.tar.gz` sha256 `c67f8f1f15102007d6049eeb751b59ab8d29bdb02c017d54ac08794ea06262c6` |
| SBOM, 0.13.7 against 0.13.8 | yes | `uv export --locked --quiet --package cloud-crawler-core --no-dev --format cyclonedx1.5 -o sbom/cloud-crawler-core.cdx.json` in the same two copies | Not byte-identical, but the same size (19,051 bytes) and the same five components (`annotated-types` 0.8.0, `pydantic` 2.14.3, `pydantic-core` 2.50.4, `typing-extensions` 4.16.0, `typing-inspection` 0.4.4). Only three lines differ: `metadata.tools` names uv 0.13.8, and `serialNumber` and `timestamp`, which are new on every run with either version |
| Documentation site links | yes | `uv run --locked --group docs python scripts/build-pages.py` (in the 0.13.8 scratch copy) | 23 pages built; every internal link and fragment resolves |
| Workflow syntax | yes | `actionlint` 1.7.12 (the `actionlint-py` package) on the five changed workflows, ignoring only its unknown-label message for `ubuntu-26.04` | No findings |
| Workflow rules | yes | `zizmor` 1.31.1 `--offline .github/workflows` | One low finding (`self-repository` in `rehearse-self-merging-pr.yml`), the same as on `main`; none in a changed file |
| Azure MCP contract test | no | `make test-contract` | Not run: it starts the real Azure MCP server through `npx`, and nothing in it changed (uv does not take part) |
| The workflows on GitHub, the release's attestation and publishing jobs | no | | They run on the pull request and on a release |

uv 0.13.8, like 0.13.7, prints a warning that `UV_NATIVE_TLS` is deprecated; that variable is set by this session's
sandbox, and no workflow or script in this repository sets it.

## Ran for the workflow linters and the uv pin check

Run on 2026-11-14 on the branch `claude/ci-linters-1707`, from `main` at `9a5e1c9`, on Linux with CPython 3.15.2 and
uv 0.13.8 (installed with `pip install uv==0.13.8` into a scratch virtual environment). The change adds actionlint,
zizmor and hadolint, and a check that every workflow installs the uv `ci.yml` names, to the `lint` job
([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707), following
[issue #1575](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1575)). Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| The pinned linters are the published ones | yes | `sha256sum` on `actionlint_1.7.12_linux_amd64.tar.gz` and `hadolint-linux-x86_64` downloaded from their v1.7.12 and v2.14.0 releases, compared with each release's own checksum file; the PyPI JSON for `zizmor` 1.31.1 | `8aca8db9…a3d8`, `6bf22694…5a47` and `58e878eb…c410`, the same as the lab edition's `ci.yml` and as published |
| The install step | yes | The step's script, run as written with `RUNNER_TEMP` set | Exit 0: both `sha256sum -c` lines `OK`, zizmor installed with `--require-hashes` |
| actionlint | yes | `actionlint -color`, with `.github/actionlint.yaml` and shellcheck 0.11.0 on the `PATH` as on the runner | Exit 0, no findings |
| zizmor | yes | `zizmor --offline --format=github --config .github/zizmor.yml .github/workflows .github/actions` | Exit 0; `.github/actions/self-merging-pr/action.yml` is audited too. With `--no-config` the one ignored finding (`self-repository`, `rehearse-self-merging-pr.yml:47`) is the only one, exit 12 |
| How the zizmor ignore follows the line | yes | The same zizmor run with the step moved by inserting or deleting comment lines at the top of the workflow | The `uses:` line at 45, 46 or 49 is reported; at 47 or 48 it stays ignored, so a one-line move down is not noticed; the comment in `.github/zizmor.yml` says so |
| The `$/` form zizmor asks for | yes | actionlint 1.7.12 on a scratch workflow with `uses: $/.github/actions/x` | actionlint fails: `specifying action "$/.github/actions/x" in invalid format because ref is missing`; so the line is ignored, not changed |
| hadolint | yes | `hadolint --failure-threshold warning --format tty infrastructure/docker/Dockerfile` (the file list the step builds) | Exit 0, no findings |
| The uv check passes | yes | `python scripts/check_uv_pins.py .github/workflows/pages.yml .github/workflows/publish-core.yml .github/workflows/security.yml .github/workflows/dependabot-lockfiles.yml`, the line `ci.yml` runs | Exit 0: `uv 0.13.8 everywhere: 11 files read, 4 required installs found` |
| The uv check's tests | yes | `uv run pytest -q tests/unit/test_check_uv_pins.py` | 73 passed: 50 made-up changes that must fail (each named file is in the error), 21 that must pass, the line number in an error, and this repository with the file list from `ci.yml`. Among them: everything the earlier shell version was tried on, plus `UV==0.13.7`, `Uv[foo.bar]==0.13.7`, `uv~=0.13.8`, `uv===0.13.8`, `uvx uv@0.13.7`, `pip3 install UV`, `uv pip install uv`, a nested composite action, an `action.yaml`, a workflow in a subfolder, `UV_VERSION=0.13.7` written to `GITHUB_ENV`, `$UV_VERSION` in a file that sets none, the uv image at another tag, and `ci.yml` without `UV_VERSION`; a listed workflow whose only install is `echo "uv==0.13.8"`, a YAML comment, a shell comment in its `run: |` block, or a `script: |` block that is not `run:`; `UV_VERSION` set only in a comment, or only echoed; and another uv or `UV_VERSION` in a comment. Passing: `pyuv==1.0`, `uvicorn==0.30`, `uv-dynamic-versioning==0.8`, `uv_==0.13.7` (pip refuses it as a name), `uv[x]==0.13.8`, plain `uv` commands, `echo uv > file`, setup-uv named only in a comment, and `UV_VERSION` set in `env` (also with a stray comment), in a flow-style `env`, by `export` in the `run: |` block, or through `GITHUB_ENV`, and the install in a `run: |` block or with a comment after it |
| The two gaps in the first script are closed | yes | The same tests against the script as it was at `0892a41`, then against the new one | At `0892a41`: 6 failed (a listed workflow whose only install was echoed, a YAML comment, a shell comment or a `script: |` block, and `UV_VERSION` set only in a comment or only echoed); with the new script: 70 passed |
| Copilot's third review: an install only where a command starts, and a commented-out install never counts | yes | With the previous script, the two new cases fail (`echo 'pip install "uv==0.13.8"'` as a listed workflow's only install passed; `# pip install uv` in a comment failed the check); with the new script: 73 passed. The real tree: 11 files read, 4 required installs found |
| The tests catch a broken script | yes | The same tests after breaking the script on purpose, one change at a time (restored after each) | Without the lower-casing of the name: 3 failed (`UV==0.13.7`, `Uv[foo.bar]==0.13.7`, `pip3 install UV`). Reading `.github/actions` one level deep only: 1 failed (the nested action) |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 92 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Base image pins and release version | yes | `bash scripts/check-versions.sh`, `python scripts/check-release-version.py` | Exit 0 each |
| zizmor's runtime | yes | `file` on the installed `zizmor` | An ELF executable: the wheel carries a native program, so only the install step's `python3 -m venv` needs Python, and `tests/unit/test_workflow_runtime_setup.py` already requires `setup-python` before it (with the step's `if:` removed the test fails naming the install step) |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2273 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate |
| The new steps on GitHub | no | | They run on the pull request |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |

## Ran for round three of the workflow runtime check

Run on 2026-11-14 on the branch `claude/runtime-check-round3-1707`, from `main` at `a270e1e`, on Linux with CPython
3.15.2 and uv 0.13.8. The change replaces `tests/unit/test_workflow_runtime_setup.py` with round three of the check,
taken from the canonical Python copy in `saulpatinojr/HCW-NetworkEyes_App` (merge commit `9b96396`,
[HCW-NetworkEyes_App#399](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/399)), which gives the same answers as the website's JavaScript copy (merged as `4be949f`,
[HCW-HybridCloudWorks#1722](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1722); issue [HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). It keeps this repository's lists,
whose note now also names `scripts/check_uv_pins.py` (run with `python`, starts nothing). Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install | yes | `uv sync --all-packages` | Exit 0, `Checked 67 packages` |
| Lint and format | yes | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 94 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2475 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. 901 of them are in `tests/unit/test_workflow_runtime_setup.py` (699 before), at this pull request's first push; after the fixes below, 2623 passed and 1049 in that file |
| Same logic as the canonical copy | yes | The Python syntax trees of this file and the canonical copy at `9b96396` compared with the lists and docstrings left out, and the docstrings and comments compared word for word apart from the note naming the copy and the notes above the four lists; then the case sets below through both | Identical syntax trees and wording. 12,975 round-three cases (6,021 command readings, 6,861 `pipx` cases, 93 condition cases, each command and `pipx` case also with its two shell texts and, for commands, its `sudo` reading), the reviewer's 348 (118 command readings, 40 `sudo`, 74 `pipx`, 116 made-up workflows) and the 66,583 cases of round two: 0 disagreements |
| New findings in this repository | yes | The check over `.github/workflows/*.yml` and `.github/actions/*/action.yml` (11 files) with the copy on `main` and with the new one, no exception list applied; then each `INDIRECT_RUNTIME` step's own `run:` text read by the new copy | None: the same (empty) unset-step, `pipx` and floor findings as before, and none of the three `INDIRECT_RUNTIME` steps is read on its own, so all three stay |
| The new `lint` job is still covered | yes | The check on `ci.yml`'s text with the `if: ${{ !cancelled() }}` of the `lint` job's `setup-python` taken out (in memory, not on disk) | The check names `Install actionlint, hadolint and zizmor (pinned, digests checked)` and `Every workflow uses the uv this workflow uses`, as it should |
| Documentation site links | yes | `uv run --locked --only-group docs python scripts/build-pages.py` (it renders this file and `CHANGELOG.md`) | 23 pages built; every internal link and fragment resolves |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |
| The workflows on GitHub | no | | They run on the pull request |

Then, on the same branch, the six fixes from Copilot's review of the round-3 pull requests, the one from a review of
those fixes and the six from Copilot's second round, taken from the canonical Python copy (`ef14b90` for a `sudo` inside
a script `sudo` runs, `82b9258` for five more, `2de76af` for `env -u PATH`, `command -p` and free-threaded names,
`55e94dd` and `85fe01c` for the second round) and the website's copy (`9281f4e8`, `e5ac25e6`, `ab74c787`, `c2fdfc0d` and
`1e85a206`, merged in [HCW-HybridCloudWorks#1723](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1723)),
which made them first.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Lint and format | yes | `uv run ruff check . && uv run ruff format --check .` | All checks passed; 94 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2623 passed, 1 deselected; coverage 98.22 percent. 1049 of them are in `tests/unit/test_workflow_runtime_setup.py` (901 before these fixes) |
| The new tests fail on the code before | yes | The new tests and changed cases added to the file as it was before them, then `pytest` on them | The first six fixes' 70 new tests and one changed case: 49 of the 86 tests they touch fail. The review's 40 new tests and longer timing test: 25 of 41 fail (the timing test took about two minutes). Copilot's second round, 32 new tests and three changed cases: 19 of the file's 1049 tests fail |
| Same logic as the canonical copy | yes | The Python syntax trees of this file and the canonical copy at `85fe01c`, docstrings removed | The same, apart from this repository's lists, as before the change; the new made-up workflows and refused texts are written as adjacent strings |
| Same answers as the canonical copy | yes | The 49,200 generated cases of these changes (replaced, removed or cleared PATH, `command -p`, runner paths and versions, free-threaded names, one-line `case` clauses, the step's `shell:` for pipx and for a listed step, workflow-level matrix values, one-line `defaults:`), the 4,844 nested-sudo cases and the review's 348 inputs, through both copies | 0 disagreements; of the 348, one answer moved with the pre-PR review's fix and moved back with Copilot's second round (`pipx run --python python3.15t x` is reported again), the same in both copies |
| Real workflows | yes | The check over the workflows of all nine HCW repositories, before and after | The same findings before and after, and the same as the canonical copy's, repository by repository |

## Ran for the move to Python 3.15.2 as the minimum

Run on 2026-11-14 on the branch `claude/python-3.15.2`, from `main` at `a270e1e`, on Linux with CPython 3.15.2 and
uv 0.13.8 (the version the workflows install). The change moves `requires-python` in both `pyproject.toml` files from
`>=3.15.1,<3.16` to `>=3.15.2,<3.16` (owner decision 2026-11-14: the latest stable 3.15 release). Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Lock | yes | `make lock` | 70 packages resolved; only the lock's `requires-python` line changed; no package version moved; `requirements.lock.txt` unchanged |
| Which uv offers 3.15.2 | yes | `uvx uv@0.13.5 python list 3.15 --all-versions --only-downloads`, and the same with 0.13.6 | 0.13.5 offers 3.15.0 and 3.15.1; 0.13.6 adds 3.15.2 |
| Setup | yes | `make setup` | Exit 0 with `uv python pin --no-project 3.15`; before that change, `uv python pin 3.15` stopped with "The requested Python version `3.15` is incompatible with the project `requires-python` value of `>=3.15.2, <3.16`" |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 94 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Base image pins and release version | yes | `bash scripts/check-versions.sh`, `python scripts/check-release-version.py` | Exit 0 each |
| The engine wheel's range | yes | `uv build --no-create-gitignore --package cloud-crawler-core`, then `python scripts/verify-core-wheel.py` on the wheel | `Requires-Python: <3.16,>=3.15.2`; wheel verified, 24 files |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2273 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |
| Image build | no | | Not run: the image's base is already `python:3.15.2-slim-trixie` and no file it contains changed |

Then, after `main` at `23aa8ef` (round three of the workflow runtime check) was merged into the branch, on the same
machine with CPython 3.15.2 and uv 0.13.8:

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 94 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2623 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. The count is round three's; this change adds no test |

Then round four of the workflow runtime check was brought into the branch (Copilot's review of this pull request
noticed that the round-three check still accepted Python 3.15.0). It moves the check's Python floor to 3.15.2. On the
same machine with CPython 3.15.2 and uv 0.13.8:

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 94 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2703 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. The runtime check grows from 1049 to 1129 cases |
| Same answers as the canonical copy | yes | 60,632 generated cases run through this copy and HCW-NetworkEyes_App's (main, round four) | 0 disagreements; the workflows of all 25 local HCW clones give the same findings through both |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |

## Ran for the licence text in the engine wheel and sdist

Run on 2026-11-14 on the branch `claude/package-licence-1707`, from `main` at `9b32b20`, on Linux with CPython 3.15.2
and uv 0.13.8 (the version the workflows install), after a pre-merge review of the pull request. The change ships the
root `LICENSE` in the `cloud-crawler-core` wheel and sdist, and `scripts/verify-core-wheel.py`, the check the release
runs on the wheel, refuses a wheel without it or with a copy that differs from the root `LICENSE`. The review moved the
"uv not on PATH" skip in `tests/unit/test_core_wheel.py` from the whole file onto the `dist` fixture, so the test that
the package's `LICENSE` is a copy of the root one runs even without uv, and added the licence to the description of the
check in `publish-core.yml` (its header comment and the step's name) and in `README.md`. The step's name is not a
required check (rulesets match job names) and nothing else refers to it. Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 95 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2710 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. The 7 new tests in `tests/unit/test_core_wheel.py` build the wheel and sdist as `publish-core.yml` does, find the licence in both, and show the release check accepts the built wheel and refuses one without the licence, one whose licence is only the `MIT License` heading and one not declared MIT |
| The drift test runs without uv | yes | `.venv/bin/python -m pytest -q --no-cov tests/unit/test_core_wheel.py` with `PATH=/usr/bin:/bin` (no uv), then the same on the file as it was before the review | After: 1 passed (the licence-copy test), 6 skipped (`uv not on PATH`). Before: 7 skipped |
| actionlint | yes | `actionlint -color` (1.7.12, with `.github/actionlint.yaml` and shellcheck 0.11.0 on the `PATH`) | Exit 0, no findings |
| zizmor | yes | `zizmor --offline --format=github --config .github/zizmor.yml .github/workflows .github/actions` (1.31.1) | Exit 0, no findings |
| yamllint | yes | `yamllint -c .yamllint.yaml .github/workflows/publish-core.yml` | Exit 0 |
| The release on GitHub | no | | Runs only on a dry run or a tag; the pull request runs the tests above |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |

## Ran for round five of the workflow runtime check

Run on 2026-11-14 on the branch `claude/runtime-round5-1707`, from `main` at `e9c1212`, on Linux with CPython 3.15.2
and uv 0.13.8 (the version the workflows install). `tests/unit/test_workflow_runtime_setup.py` takes round five of the
check from the canonical Python copy in HCW-NetworkEyes_App (merged as `6e7f5c0`,
[HCW-NetworkEyes_App#405](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/405)), which is kept the same as the
website's copy (merged as `5a7e7f4a`,
[HCW-HybridCloudWorks#1726](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1726); issue
[HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). Only this repository's
lists differ, and one new test's one-line workflow, written as adjacent strings to fit 120 columns. Round five is the
last planned round (owner decision 2026-11-14). Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; `Checked 67 packages`; all checks passed; 95 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2715 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. The runtime check grows from 1129 to 1134 cases |
| Same code as the canonical copy | yes | syntax trees compared with Python's `ast` module | Identical once the docstrings and the four lists are set aside; the same 114 test functions in the same order |
| Same answers as the canonical copy | yes | 94,952 generated cases of round five and the rounds before it, run through this copy and HCW-NetworkEyes_App's at `6e7f5c0` | 0 disagreements (before this change: 10,084, all round-five forms); the 386 workflow and composite-action files of every HCW clone and worktree in this session give the same findings through both, and this repository reports nothing |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |
| actionlint, zizmor, CI on GitHub | no | | No workflow changed; CI runs on the pull request |

## Ran for the provenance file on the release

Run on 2026-11-24 on the branch `claude/ecstatic-einstein-4z5zkt-provenance`, from `main` at `dd55b55`, on Linux with
CPython 3.15.2 and uv 0.13.8 (the version the workflows install). The change makes `publish-core.yml` attach the
build provenance to the release as `cloud_crawler_core-<version>.intoto.jsonl` (a signed record of which workflow, tag
and commit built the wheel and the sdist). No workflow was started, no tag was pushed and nothing was published.
Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; `Checked 67 packages`; all checks passed; 95 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 2743 passed, 1 deselected; coverage 98.22 percent against the 96 percent gate. `tests/unit/test_release_publish.py` and `tests/unit/test_workflows.py` grow by 28 cases: the file as JSON lines, each refusal (missing, wrong name, wrong version, extra file, not provenance, not these files), and the workflow wiring |
| The action's output | yes | `action.yml` and `src/main.ts` of `actions/attest` at the pinned commit `1e69f48acb82d1966a394da916b4c1698aa569d6`, fetched from `raw.githubusercontent.com` | The output is `bundle-path`. The step makes one attestation for all its subjects and appends it to that file as one line of JSON, so one step that attests the wheel and the sdist gives one bundle naming both |
| The file against a real release | yes | The provenance bundle of `v0.1.1` (made by the tag run, read from GitHub's attestation API) written by `python -I scripts/release-publish.py write-provenance`, then `python -I scripts/release-publish.py verify-attestations ... --provenance-dir`, with the wheel and the sdist downloaded from the `v0.1.1` release page; gh 2.89.0 | One line written. Both files verified against the file with `--signer-workflow`, `--source-ref refs/tags/v0.1.1` and `--source-digest`, and the four store checks passed. The plain form `gh attestation verify <wheel> --repo saulpatinojr/HCW-CloudCrawler_App --bundle <file>.intoto.jsonl` exited 0. With one byte added to the sdist, the same command failed (`Error: verifying with issuer "sigstore.dev"`) |
| Workflow syntax and security | yes | `actionlint` 1.7.12 and `zizmor` 1.31.1 `--offline --config .github/zizmor.yml .github/workflows .github/actions` | actionlint clean, without shellcheck (not installed in the session; CI runs it). zizmor: no findings (the one ignore already recorded) |
| The workflow itself | no | `publish-core.yml` on GitHub | Not run: a session does not start a publishing workflow. Not seen, therefore: that the `provenance` step's `bundle-path` file is readable by the next step on a GitHub runner, the second artifact's upload and download, `gh attestation verify --bundle` with the runner's gh, and the release with four files. A dry run on `main` with "attest" ticked (after this is merged) exercises all of that except the attaching; the first tag after `v0.1.1` proves the rest |
| The Scorecard score | no | | Scorecard was not run. The score is its documented rule applied by hand: an asset ending `.intoto.jsonl` on a release counts as provenance |
| Azure MCP contract test | no | `make test-contract` | Not run: nothing it reads changed |

## Ran for the hosted Azure MCP connection (ADR 0008, follow-up (a))

Run on 2026-12-18 on the branch `kb-cc-http`, on Linux with CPython 3.15.3, uv 0.13.17 and Node.js 24.22.3. The change adds the App's side of the hosted connection: the `http`
value of `CC_AZMCP_MODE`, its six settings, the HTTP host and the managed identity token request. The engine
(`packages/cloud-crawler-core`) was not changed.

**Read this first.** Everything below ran on one computer against fakes, plus the real Azure MCP Server 3.0.0 started
on that computer's own address and asked only `initialize` and `tools/list`. **No token was ever requested from a real
managed identity. No call to Azure was made. The container image was never built or run.** No workflow was started,
nothing was pushed and nothing was published.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Install, lint and format | yes | `uv sync --all-packages`, `uv run ruff check .`, `uv run ruff format --check .` | Exit 0; all checks passed; 104 files already formatted |
| Lockfile export | yes | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock`. `pyproject.toml` now names `httpx2==2.16.0`; `uv lock` and `scripts/export-lockfiles.sh` changed only the lines that say what needs it. No package was added or moved |
| Base image pin, release version | yes | `bash scripts/check-versions.sh`, `uv run python scripts/check-release-version.py` | `ok FROM python:3.15.3-slim-trixie@...`; `release version consistent: 0.1.1` |
| Tests | yes | `uv run pytest -q --cov=packages --cov=src` | 3030 passed, 3 deselected (the three tests marked `azmcp`); coverage 98.47 percent against the 96 percent gate. 276 cases are new: 133 in `tests/unit/test_http_host.py`, 102 in `tests/unit/test_http_host_hardening.py`, 34 in `tests/security/test_hosted_connection_boundary.py`, 7 in `tests/acceptance/test_acceptance_azure_mcp_http.py` |
| Azure MCP contract tests | yes | `make test-contract` (`uv run pytest tests/contract -q -m azmcp`) | 3 passed: the stdio test as before, and two over HTTP (see the next table). No `azmcp server start --transport http` process was left running afterwards |
| Documentation site | yes | `uv run python scripts/build-pages.py` | `built 25 pages in _site; every internal link and fragment resolves` |
| Security tests | yes | part of the test run (`tests/security`) | Passed. The Makefile has no separate security target |
| Workflow linters | no | `actionlint`, `zizmor` | Not installed in the session. Only comments changed in `ci.yml`; the workflow tests in `tests/unit` read the file and passed. CI runs both |
| The image | no | `make image`, the `image` job | Docker was not available. The image's contents do not change (`httpx2` was already installed in it) |

What the new tests prove, and against what:

| What | Against | Result |
| --- | --- | --- |
| Each start-up refusal | `Settings.from_env` and a fresh process (`python -m cloud_crawler_appliance`) | 34 bad combinations each raise an error that names the setting and never repeats its value; 15 combinations of a hosted setting with another mode are refused; a fresh process exits 3 with `startup_refused`. Still refused under `AZURE_CLIENT_SECRET` in the `http` mode |
| Each error code | The in-process fake server and fake identity endpoint (`tests/hosted_fakes.py`, no socket) | `server_unreachable`, `server_timeout`, `server_auth`, `identity_unavailable` and `server_version` each come from the failure they name. A sixth code, `overloaded`, was added in review (see below) |
| The two single retries | The same fakes | Opening is tried once more, after a recorded wait of one second, when nothing answered; a `401` gets one fresh token and one more try. A timeout, a `403`, a gateway error and a tool call are never tried again |
| An unreachable server writes nothing | The whole appliance over real loopback sockets, with the server's address pointing at a closed port | The tool answers `server_unreachable`, the evidence list and the review list are empty, and `/api/health` still counts zero evidence |
| The token is never written | Log lines, error text, tracebacks, the ledger, the run record and the working folder | 12 failure paths and the successful run: no token, identity header, address, audience, client id, subscription id or server reply text in any of them |
| The identity request has the documented shape | The fake identity endpoint | `GET`, the header `X-IDENTITY-HEADER`, and exactly `resource`, `api-version=2019-08-01` and `client_id`, as Microsoft Learn's "Managed identities in Azure Container Apps" (REST endpoint reference) describes; read with the Microsoft Learn documentation tool on 2026-12-18 |
| The version check | The fake server | `4.0.0-beta.1`, `2.9.9`, `30.0.0`, an empty version and a server that does not identify itself are all refused before any tool is called |
| Redaction and the hash taken first | The fake server returning a result with two secret-named fields | The stored record's hash equals the hash of the result as it arrived, and neither value is in the stored record |
| `callsAzure` | The MCP server built with the HTTP host | `true` on `collection_run_azure` only |
| The real server over HTTP | `npx @azure/mcp@3.0.0 server start --transport http ...` on `127.0.0.1`, with the arguments ADR 0008 lists (`mcp_host.contract.http_server_args`) | The App's own HTTP host opened it, the server reported `3.0.0`, and its twelve tools equal the committed snapshot. This test adds `--dangerously-disable-http-incoming-auth`, **for the test only and on this computer's own address only**, because no directory exists there to issue a token |
| The real server with its sign-in on | The same package without that switch, with placeholder directory values | The App's HTTP host got `server_auth`; `GET /health` answered `200` without a token; a `POST` without a token answered `401` with `WWW-Authenticate: Bearer` |

Did not run, and where each is proven:

| Not run | Why | Where it is proven |
| --- | --- | --- |
| A token request to a real managed identity | No Azure, no container app, no identity in the session | The owner's first deployment (ADR 0008, "Validation"). Until then the value Azure really puts in `IDENTITY_ENDPOINT` has not been seen; the code accepts an `http://` or `https://` address and answers `identity_unavailable` for anything else |
| A token accepted by a real Azure MCP Server | The same | The same deployment: one `collection_run_azure` returning evidence with identity mode `managed-identity` |
| Any call to Azure | Agent sessions never call live Azure (`CLAUDE.md`) | The same deployment |
| HTTPS between the two containers | Needs the Container Apps environment | The same deployment |
| The container image | Docker was not available | The `image` job on the pull request; the image publishing follow-up of ADR 0008 |
| The pull request's checks on GitHub | Nothing was pushed from this session | The pull request |

After an independent review of the first version, these were added and each was proven by breaking the code on
purpose: 29 single changes were made to the source, one at a time, the test named for it was run, and the change was
undone. 26 times the test failed; 3 times it hung until it was stopped after 60 seconds, which is the failure those
three tests exist to prevent (a request, an identity request and a wait with no limit).

| What | Against | Result |
| --- | --- | --- |
| No answer breaks a run's record | The fakes, through `collect` and through the `collection_run_azure` tool | A body of 200,000 opening brackets, a result nested 3,000 levels deep, a number such as `NaN`, an empty result, and a result with more rows than the limit each become a code for that one tool; the run record exists, carries the code, and holds the evidence of the other four tools. A cancellation and a keyboard interrupt still pass through |
| The token and the identity header go nowhere else | The fakes, and one test over real loopback sockets with `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY` pointing at a listener that counts connections | A redirect (301, 302, 303, 307, 308) to a second host is not followed by either client; the proxy listener was offered no connection; no request to the server carries the identity header and none to the identity endpoint carries a token; no request leaves before a token is held; the body of a refusal is never read; a token is dropped at least 30 seconds before the longest allowed call could outlive it |
| Nothing waits without limit | The fakes, with a body that sends one byte every 20 milliseconds for ever | The request is cut off at the total time and answers `server_timeout`, and the next tool is still called; a second run answers `overloaded` after its wait and the host is free again afterwards; the host is released even when closing its connection fails |
| Reading what the server sends | The fakes | Event streams with CR LF, LF and CR line ends and a leading byte-order mark are read; text holding U+2028, U+0085 and six other unusual line characters is kept whole; a `protocolVersion` that is not a date, or a name over 200 characters, is refused as `server_version` |
| The version rule | One shared function, both hosts | `3.0.0` and `3.0.0+build` pass; `3.0.01`, `3.0.0-beta-evil`, `3.0.0.1` and 13 other values do not. The real server reported a passing value in both contract tests, and every recording and the snapshot pass |

One behaviour changed for the `stdio` and `recorded` modes too: a result the engine refuses (for example too many
rows) used to stop the run with an internal error; the run now records the engine's code for that tool and carries on.
One was deliberately left: an empty answer is still stored as an empty observation in those two modes
(`docs/known-limitations.md`, "Known rough edges"); only the `http` mode refuses it.

Things worth knowing that the tests do not settle:

- While the test servers ran, the session's network refused connections to `*.in.applicationinsights.azure.com`
  (Microsoft's usage telemetry), although the tests set `AZURE_MCP_COLLECT_TELEMETRY=false`. Other Azure MCP processes
  were running in the same session, so those attempts cannot be pinned on the test servers. ADR 0008 records the same
  observation (fact 17).
- Microsoft's page says the platform keeps tokens for about a day and that "forcing a token refresh isn't supported".
  So the fresh token the App asks for after a `401` may be the same token again; the App then answers `server_auth`.
- A local test server without sign-in (`CC_AZMCP_AUTH=none`, this computer's own address only) is reported by
  `/api/health` as `http-local-test-no-identity`, and its evidence says identity mode `none`, so it is never mistaken
  for a hosted run.

## Ran for the image release and the deployment code (ADR 0008, second follow-up)

Run on 2026-12-18 on a Linux session, on the branch `kb-cc-publish` brought up to date with `main` at `52f6d70`, with
Python 3.15.3, uv 0.13.17 (the workflows install 0.13.8), Node.js 24.22.3 (CI uses 26), Terraform 1.17.3 and the providers `azurerm` 4.81.0 and `azuread` 3.10.0.

> **What this section does not show.** No image was built, pushed, signed or published. The workflow
> `publish-images.yml` has never run on GitHub. Nothing was deployed, `terraform apply` was never run, and no call to
> Azure or to Docker Hub was made. Docker was installed in the session but its service was not running, so every
> check of the image below is a check of the files, or of the scripts against stand-ins.

| Check | Command | Result |
| --- | --- | --- |
| Dependency resolution | `uv sync --all-packages` | Exit 0, after the three dependency updates merged on `main` that day (GitHub Actions pins, `httpx2` 2.18.1, `uvicorn` 0.57.0). None of the moved action pins is one this change uses. |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | `All checks passed!`; 106 files already formatted. |
| Lockfile export | `bash scripts/check-lockfiles.sh` | `lockfile export matches uv.lock`. |
| Image pins | `bash scripts/check-versions.sh` | Two `ok FROM python:3.15.3-slim-trixie@sha256:b70a…` lines and `ok azure_mcp_image_ref default mcr.microsoft.com/azure-sdk/azure-mcp@sha256:7928ff32…e2fa`. |
| Release version guard | `uv run python scripts/check-release-version.py` | `release version consistent: 0.1.1`. |
| Unit, security, acceptance | `uv run pytest -q --cov=packages --cov=src` | 3193 passed, 3 deselected after the review fixes below (3128 before them) (the `azmcp` contract tests); coverage 98.47 percent against the 96 percent gate. The engine (`packages/`), the application (`src/`) and the contract snapshot are unchanged by this change. |
| Azure MCP 3.0.0 contract | `make test-contract` | 3 passed in 14.46 s (stdio and HTTP on `127.0.0.1`, `initialize` and `tools/list` only). Each test stopped the server it started. |
| Documentation site | `uv run python scripts/build-pages.py` | `built 26 pages in _site; every internal link and fragment resolves` (one more page than before: Deploy to Azure). |
| Workflow syntax | `actionlint` 1.7.12 (the release CI pins, sha256 checked) | Without shellcheck: no findings. With shellcheck 0.12.0 on the path: no finding in `publish-images.yml`; three `SC2337` warnings in steps that existed before this change (two in the `image` job of `ci.yml`, one in `repository-admin.yml`). They were left as they are: the `ci` run on `main` at `52f6d70` is green ([run 50262933018](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/50262933018), read with the GitHub API), so the shellcheck on GitHub's runner does not report them. |
| Workflow security | `zizmor` 1.31.1 `--offline --config .github/zizmor.yml .github/workflows .github/actions` | `No findings to report.` |
| Shell scripts | `shellcheck` 0.12.0 on `image-proofs.sh`, `sign-image.sh`, `verify-signed-image.sh`, `check-versions.sh` | No findings. |
| Terraform format | `terraform fmt -check -recursive infrastructure/terraform` | No output, exit 0. |
| Terraform validate | `terraform init -backend=false -input=false -lockfile=readonly`, then `terraform validate` | `Success! The configuration is valid.` The providers came from `releases.hashicorp.com` (the registry host was not reachable from the session), checked against HashiCorp's SHA256SUMS and then against the hashes in the committed `.terraform.lock.hcl`, which is the Cloud Assessor App's lock file for the same two versions. |
| Terraform tests | `terraform test` (mocked providers, plan only) | `Success! 15 passed, 0 failed.` No credential, no network call to Azure. |
| Azure MCP image digest | A manifest request to `mcr.microsoft.com/v2/azure-sdk/azure-mcp/manifests/3.0.0` | The `docker-content-digest` header was `sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa`, the digest ADR 0008 recorded. |
| Mutation check of the new tests, first pass | A script applied one change at a time to the workflow, the scripts, the Terraform files, `versions.env`, `ci.yml` or `repository-admin.yml`, ran the test files that should notice, and restored the file | 39 of 39 caught. Among them: the dry run gains `id-token: write`, a login or a push; the publishing job loses `DOCKERHUB_ENABLED` or also runs on a manual run; the tag filter becomes `v*`; a login takes a stored password; the tag step moves before the scan; the scan or the verification is removed or allowed to fail; the verification accepts a branch; a proof is dropped from `image-proofs.sh`; `--read-only` leaves the Azure MCP arguments or a `--dangerously` switch joins them; the Azure MCP app becomes external; Reader becomes Contributor; the appliance is handed the Azure-reading identity; a password appears on the app registration; `image_ref` accepts a tag; a digest moves in one place only; the CI job applies. The first pass caught 38: `terraform -chdir=… apply` slipped past a test that looked for the two words side by side, and the test was corrected. **This first pass did not cover softened gates:** an independent review then found six changes it had not tried and that the tests missed (below). |
| Mutation check of the Terraform tests | Seven single changes to `main.tf`, `auth.tf` or `azure-mcp-args.json`, each followed by `terraform test` | 7 of 7 failed the tests: an external Azure MCP app, two replicas, Contributor, the external-appliance refusal removed, a wrong probe path, a role for people instead of applications, and arguments without `--read-only`. |

### What the image release tests are, and are not

`tests/unit/test_publish_images.py` reads `publish-images.yml` as text and runs the three new scripts with stand-ins
for `docker`, `curl` and `cosign` that answer the way a good image and a failing tool do. That proves the gate and the
order written in the file, and the scripts' own refusals. It does not prove:

- **that the image builds or passes the proofs.** `scripts/image-proofs.sh` never met a real image here. Proofs 1, 2,
  5, 6, 7 and 8 are the ones `ci.yml`'s `image` job already makes on every pull request against a real build; the
  read-only start, the Node.js check and the cloud SDK check run for the first time in the owner's first dry run.
- **the Docker Hub login, the push by digest, the signing and the verification.** They cannot be rehearsed: the
  Docker Hub rule trusts version tags only, so a run on `main` cannot log in. **The first real version tag is the
  first time those steps run at all.** If one fails, that version has no published image; the engine wheel is
  released by `publish-core.yml` and is not affected, and the fix ships with the next version. The two signing
  scripts are adapted from the NetworkEyes App's, which run in that repository's releases.
- **that `docker buildx imagetools create` keeps the digest when it adds the tags.** The sibling workflows rely on it;
  it was not observed here.
- **the Docker pages in the README's owner steps.** They could not be opened from the session.

### What the deployment code tests are, and are not

`terraform test` plans against mocked providers, and `tests/unit/test_terraform_appliance.py` reads the files as
text. Together they prove what the files say: two internal apps, one copy each, the probes, the arguments, Reader
only, no secret, a digest only. **Not verified, and waiting for the owner's first deployment:** that Azure accepts
the configuration; that the Azure MCP image honours arguments passed this way (ADR 0008, fact 16); that a token from
the appliance's identity is accepted by the Azure MCP container; that the appliance reaches it at the address the
plan builds; that neither health probe fails; that the Azure MCP container does not redirect plain HTTP (the switch
`azure_mcp_disable_https_redirection` exists for that case and is off); which directory role is the smallest that
can create the app registration and assign its role; and the five checks under "Validation" in ADR 0008, three of
which need a caller inside the environment whose commands are not written yet.

### Required check

`terraform` is in `REQUIRED_CHECKS` of `repository-admin.yml` and in the test that pins the list. **The live
ruleset was not changed** (a session cannot change it, and did not try): until the owner runs `protect-main` with
apply, as the README describes, the check runs on pull requests but is not required.

### After an independent review of the first commit (same day)

A review of the first commit found one serious fault and several gaps in the tests. Each was fixed and then tested.

- **A re-run could have moved a published version's tags.** Every build applies Debian's security upgrade, so a
  second build of the same commit is a different image; "Re-run failed jobs" on a tag whose image was already
  published would have built a new image and moved `v<version>` to it. The publishing job now asks Docker Hub, before
  it builds, whether the version tag exists (`scripts/refuse-published-tag.sh`), and stops when it does or when it
  cannot tell. The version tag is now created first and on its own. **The script itself was run against a stand-in
  for `curl` only.** Its two questions were then asked by hand on 2026-12-18, read-only, of a public sibling
  repository on Docker Hub: the token address gave an anonymous read token, a tag that does not exist answered
  `404`, and a tag that exists answered `429` (too many anonymous requests from this session's shared address), not
  `200`. So `404` is observed and `200` is not. A `429` stops the job like any other answer that is not `404`, which
  is the safe direction, and its message says to look for the tag on the Tags page. Whether a GitHub runner gets
  `200` or `429` for a published tag is not known until the first re-run of a published version; either way nothing
  is built or moved.
- **A gate could be softened unnoticed** (`|| true` after the scan, the verification or the proofs). The tests now
  hold each gate step to its exact one-line command and forbid `||`, `set +e`, `; true`, `continue-on-error` and a
  step-level `if:` in the workflow.
- **The scripts' own checks after cosign says yes were untested.** New tests run both signing scripts with a
  stand-in cosign that always succeeds and a stand-in `docker`, with the real `jq`, and break one fact at a time: the
  commit label, the subject of the provenance, its builder, its kind, the digest in the signature.
- **A broken refusal could have hung the proofs.** The two refusal runs now have a sixty-second limit; a container
  still running then counts as "did not refuse", and exit 3 is still the only accepted answer.
- **The lab opt-out's port.** The test now requires exactly one published port on that `docker run`, on
  `127.0.0.1`.

| Check | Command | Result |
| --- | --- | --- |
| Everything in the table above, again | the same commands | All exit 0. `pytest`: 3193 passed, 3 deselected, coverage 98.47 percent. `build-pages.py`: 26 pages, every link resolves. `zizmor`: no findings. `shellcheck` 0.12.0 on the five changed or new scripts: no findings. `actionlint`: the new workflow clean; the three older `SC2337` warnings unchanged. Terraform `fmt -check`, `validate`, `test`: clean, valid, 15 passed. `make test-contract` was not run again: nothing it reads changed. |
| Mutation check, second pass | The same script with the reviewer's cases and more added: 66 single changes | **66 of 66 caught.** The six the review named: the scan with `\|\| true`, the verification with `\|\| true`, the proofs with `\|\| echo skipped`, a second port on `0.0.0.0` for the opt-out run, the commit-label check not stopping the script, and the builder check not refusing. Then: the already-published step removed, moved after the build, or softened; the guard reading any unclear answer, a registry error or a missing token as "not published"; an existing tag allowed; the tag order swapped; the refusal time limit removed; a time-out counted as a refusal; a multi-line step without `set -e`. One change survived the first try (the signing script accepting the newer provenance shape, which a later check still refused); a sharper test case then caught it. |

**Still true after the fixes:** no image was built, pushed or signed; the workflow has never run on GitHub; nothing
was deployed; no call was made to Azure or to Docker Hub. The Docker ruleset screen in the README is described from
the owner's screenshots of the sibling connection, not from a page opened in the session.

## Ran for the preparation of release 0.2.0

> **What this section does not show.** Nothing was released. No tag was pushed, no workflow was started, no image was
> built or published, and no call to Azure or to Docker Hub was made. The dry runs of `publish-core.yml` and
> `publish-images.yml` on GitHub, and `scripts/pre-tag-check.py` (it reads those runs), come after this change is
> merged and are not recorded here.

Run on 2026-12-18 on the release branch, with uv 0.13.17 (the workflows install 0.13.8).

| Check | Command | Result |
| --- | --- | --- |
| Lock file | `uv lock`, then `bash scripts/export-lockfiles.sh` | Two lines of `uv.lock` changed, the `version` of `cloud-crawler-appliance` and of `cloud-crawler-core` (0.1.1 to 0.2.0). Nothing else moved, so the newer uv made no difference. `requirements.lock.txt` came out identical and is not part of the change. |
| Dependency resolution | `uv sync --all-packages` | Exit 0. |
| Lint and format | `uv run ruff check . && uv run ruff format --check .` | `All checks passed!`; 106 files already formatted. |
| Lockfile export, image pins | `bash scripts/check-lockfiles.sh`, `bash scripts/check-versions.sh` | `lockfile export matches uv.lock`; two `ok FROM python:3.15.3-slim-trixie@...` lines and the `ok azure_mcp_image_ref default` line. |
| Release version guard | `uv run python scripts/check-release-version.py` | `release version consistent: 0.2.0`. |
| The checks a tag runs | `uv run python scripts/check-release-version.py --rehearse` | `release version consistent: 0.2.0, tag v0.2.0` (the changelog section, its date, an empty Unreleased section, and no existing tag `v0.2.0` in the clone). |
| Unit, security, acceptance | `uv run pytest -q --cov=packages --cov=src` | 3193 passed, 3 deselected (the `azmcp` contract tests); coverage 98.47 percent against the 96 percent gate. No test needed a change: none pins the current version. |
| Azure MCP 3.0.0 contract | `make test-contract` | 3 passed in 11.17 s. Each test stopped the server it started (the process list was the same before and after). |
| Documentation site | `uv run python scripts/build-pages.py` | `built 26 pages in _site; every internal link and fragment resolves`. |
| Engine wheel, as the `build` job makes it | `uv build --no-create-gitignore --package cloud-crawler-core --out-dir <scratch>/dist`, `check-release-version.py --rehearse --dist <scratch>/dist --notes-out <scratch>/notes.md`, `python -I scripts/verify-core-wheel.py` on the wheel, and the CycloneDX export | `cloud_crawler_core-0.2.0-py3-none-any.whl` and `cloud_crawler_core-0.2.0.tar.gz`, nothing else; `wheel verified: ... 25 files, requires ['Requires-Dist: pydantic<3,>=2.14']`; the wheel's metadata says `Version: 0.2.0`, `Requires-Python: <3.16,>=3.15.2`, `License-File: LICENSE`; the release notes file holds the 0.2.0 section; the SBOM export exited 0. |
| Engine code since `v0.1.1` | `git diff v0.1.1..HEAD -- packages/cloud-crawler-core/src` | Two files: the version constant in `__init__.py`, and one word in a comment in `redaction.py` ("requires 3.14" became "requires 3.15"). No line of code that runs differs. Outside `src`, the package's `pyproject.toml` moved the Python floor to 3.15.2 and added the licence file. |

Not run: the workflow linters and the Terraform checks (no workflow, script or Terraform file changed), a Docker image
build, and anything on GitHub.

## Ran for the two image-scan findings (2026-12-18)

The `publish-images.yml` dry run of 2026-12-18 (run 50292915853) passed its gate and warned about two HIGH findings
with no fix available: CVE-2026-119586 in `libsqlite3-0` and CVE-2026-91094 in `dpkg`. Debian's security tracker
(read the same day) marks both `no-dsa (Minor issue)` for trixie, with fixes only in sid (sqlite3 3.55.0-1) and in
forky and sid (dpkg 1.23.12).

| Check | Result |
| --- | --- |
| Does the appliance use SQLite? | No: no `sqlite3` import in `src/` or `packages/`. |
| Lint, lockfile, versions, full test suite | `ruff check`, `ruff format --check` (106 files), `check-lockfiles.sh`, `check-versions.sh`, `pytest --cov` (3195 passed, coverage 98.47%), `actionlint` on `ci.yml`: all passed. |

**Not run here:** the image build, the new proof 4b against a real image, and the Trivy scan, because this environment
has no Docker service. The pull request's `image` job builds the image and makes the new checks; the next
`publish-images.yml` dry run and the weekly `image-scan.yml` run must report neither finding as unaccepted.

**Changed after review:** the first version purged `libsqlite3-0`. An independent review found from Debian's package
metadata that `liblastlog2-2` depends on it and the essential `util-linux` depends on `liblastlog2-2`, so apt would
refuse the purge and the build would fail. Both findings are therefore accepted instead, each guarded by proof 4b.
Debian's file list for dpkg in trixie has no `dpkg-source` (it comes with `dpkg-dev`).

## Ran for the CP1258 locale check and the register reminder (2026-12-18)

Proof 4c's check of the locale settings (`LANG`, `LC_ALL`, `LC_CTYPE`) matched only `yi_US` and CP1255, so a setting
naming CP1258, or `yi_us` in lower case, passed although the `locale -a` check and the register entry for
CVE-2026-146838 cover both. Both copies now use `*[Yy][Ii]_[Uu][Ss]*|*[Cc][Pp]125[58]*`. Ran: the guard program taken
from each copy, under `sh` with a stand-in `locale`, for ten cases (`tests/unit/test_publish_images.py`); with the old
pattern put back, eight of those tests and the marker test fail, and a separate test shows the old pattern let
`LANG=vi_VN.CP1258`, `LC_ALL=yi_us` and `LC_CTYPE=vi_VN.cp1258` through.

The new `.github/workflows/register-expiry.yml` was checked by `actionlint` and `zizmor --offline`, and by
`tests/unit/test_register_expiry.py`, which reads the file as text and runs its one bash step against the real register
and made-up ones, with the real `yq` and stand-in `gh` and `date` programs. Those run tests are skipped only where the
`yq` on the path is not mikefarah's (`yq --version` does not say so; checked with a stand-in that says otherwise: 21
skipped). They ran with mikefarah's `yq` v4.55.1, the release on GitHub's `ubuntu-26.04` runner image. That found a
real defect in the first draft: mikefarah's `yq` reads `2027-01-23` as a date and treats `+ " "` as adding a duration,
so the filter `.expired_at + " " + .id` failed; the step uses `"\(.expired_at) \(.id)"`, and a test runs the old form
on purpose against the real register to show it still fails. mikefarah's `yq` also prints one blank line for an empty
list, which the step drops. A review then brought the copies in the sibling repositories into one shape: the job runs
on `ubuntu-26.04`, an entry passes only with a `YYYY-MM-DD` date and a `CVE-`/`GHSA-` id, and the issue says how it
is closed. Each static check and each run check was broken on purpose once to see its test fail (the mutation tests in
the same file); five more breaks, each undone, also turned tests red: the old `+` form (12 tests), the id check
loosened (3), the date check loosened (1), the issue's closing sentence removed (1) and the runner set to
`ubuntu-24.04` (2). `uv run pytest -q --cov=packages --cov=src`: 3258 passed, coverage 98%. **Not run:** the workflow on
GitHub (the first Monday run, or **Run workflow** after the merge, is the check); that the `ubuntu-26.04` runner image
has `yq` on its path (the run fails at once with "yq could not read" if it does not); and the real `gh label create`,
`gh issue list` and `gh issue create` answers.

## Ran for the glibc finding (2026-12-18)

After the merge of the two findings above, the `publish-images.yml` dry run on `main` (run 50315776231, commit
66e6090) passed every proof, including 4b on the built image, and its scan reported one new HIGH finding with no fix:
CVE-2026-146838 in `libc6` and `libc-bin` 2.41-12+deb13u6. Debian's security tracker (read the same day) marks it
`no-dsa (Minor issue)` for trixie, fixed only in sid 2.44-6; the flaw needs the CP1255 character set, used only by the
`yi_US` locale. Accepted in `.trivyignore.yaml`, guarded by proof 4c. **Not run here:** proof 4c against a real image
(no Docker service in this environment); the pull request's `image` job and the next dry run make it.


## Ran for the move of the documentation to the HCW documentation site (2026-12-20)

Run on 2026-12-20 on the branch `claude/determined-ritchie-mj5zhs`, from `main` at `618f560`, on Linux with CPython
3.15.3 and uv 0.13.8 (the version the workflows install). The change deletes `docs/` (the guide pages and the
decision records moved to https://docs.hybridcloudworks.com/apps/cloud-crawler/, written in the website repository),
retires the GitHub Pages build and adds `scripts/check-docs-governance.py`. Nothing reached Azure.

| Check | Ran | Command | Result |
| --- | --- | --- | --- |
| Lint | yes | `uv run ruff check .` | `All checks passed!` |
| Format | yes | `uv run ruff format --check .` | `107 files already formatted` |
| Lock files | yes | `uv lock` (uv 0.13.8, after removing the `docs` group), then `bash scripts/check-lockfiles.sh` | `uv.lock` lost the `docs` group's four lines and nothing else; `lockfile export matches uv.lock` |
| Tests and coverage | yes | `uv run pytest -q --cov=packages --cov=src` | `3208 passed, 21 skipped, 3 deselected`; total coverage 98.47% (gate 96%). The skips are the tests that need mikefarah's `yq` |
| Documentation governance | yes | `uv run python scripts/check-docs-governance.py` | `docs governance: no docs/ folder, no Markdown outside the allowed list, every relative link resolves` |
| The site pages build | yes, in the website repository | `mkdocs build --strict` with the new `apps/cloud-crawler/` pages in the menu | Built with no warning. Run on a copy of the website's `docs/` folder without another session's unfinished pages, which were being written at the same time |
| Contract test, image build, Terraform | no | | Not touched by this change |

GitHub Pages is still turned on for this repository: checked on 2026-12-20 through the REST API (`has_pages` is
`true`, and the `github-pages` environment's newest deployment is from 2026-12-18, from `main`). Nothing rebuilds it
after this change, so the last published copy stays online, going stale, until the owner turns Pages off at
https://github.com/saulpatinojr/HCW-CloudCrawler_App/settings/pages (a cloud session cannot change that setting).

## Ran for the first collection against real Azure (2026-12-26)

Run on the owner's Windows 11 computer with the owner's agreement, over stdio with the owner's Azure CLI sign-in,
read-only, against one real subscription. No identifier or resource name from it is recorded here.

| What | Result |
| --- | --- |
| `collection_run_azure` before the fix | Five tools `ok`, 0 rows, although the subscription holds resource groups: the server's answer was in the text content, not in `structuredContent` |
| The same run after the fix | Five tools `ok`, 16 rows (2, 4, 7, 0 and 3), no error; `drift_evaluate` on two claims gave 7 contradicted and 1 supported, coverage 1.0 |
| `terraform plan` of `appliance-azure` with real tenant and subscription values and a placeholder image digest | `12 to add, 0 to change, 0 to destroy`, all Azure resources in `rg-cont-cc-dev-cus`; **nothing was applied** |
| `terraform fmt`, `validate`, `test` | Clean, valid, 17 passed |
| `pytest`, in four groups | 3,064 passed, 103 skipped, 76 failed. The 76 are in `test_publish_images.py` and `test_check_versions.py`, and failed before the change too: on this computer Python starts the Windows Subsystem for Linux `bash`, which has no distribution installed |

**Not verified:** the hosted connection over HTTP with a managed identity (its answer is read by the same function,
but no such answer was seen), `terraform apply`, a published image, and the coverage floor. The Azure MCP HTTP
contract tests cannot run on Windows (`os.killpg` does not exist there).

## Ran for the first image and the first deployment (2026-12-26)

With the owner's approval for each step, from the owner's computer. This is the evidence ADR 0008 ("Validation") was
waiting for. No real identifier is recorded here.

| What | Result |
| --- | --- |
| Release `v0.2.1` | Both dry runs green on the tagged commit, `pre-tag-check.py` said `safe to tag`, then `publish-core.yml` and `publish-images.yml` succeeded on the tag |
| The image | `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:4580bb8d2b1c29539cdd62c55b436ecbce979033a53776bc6d4a020f203f8399`; Docker Hub's `v0.2.1` names the same digest |
| `terraform apply` (from the branch that adds `sign_in.tf`) | `16 added, 0 changed, 0 destroyed`; both container apps `Running`, no restarts, both internal |
| Azure MCP app, from inside the appliance container | `GET /health` 200; a call without a token 401. It honours its arguments and answered no redirect |
| Appliance, from inside its container | `/api/health`: version 0.2.1, `azureConnectivity: http-managed-identity`, `auth: entra`; `POST /mcp` without a token 401 |
| The standard collection sequence over the hosted connection | Five tools `ok`, 18 rows, no error, `identityMode: managed-identity`. It was started by a script in the container that used the appliance's own settings and code, not through its `/mcp` endpoint |
| Opened to one address (`appliance_allowed_ip_ranges`, ADR 0009) | `3 added, 1 changed, 0 destroyed`. From that address: `/api/health` 200, `POST /mcp` without a token 401, plain HTTP redirected (301). From another address (the environment's own): 403. The Azure MCP app from outside: 404 |
| A person using it: `scripts/cloud_crawler.py read` | The owner signed in with a browser; HTTPS on the public host name and the `api://` scope worked; the run was accepted as a person's (`trigger: operator`): 5 evidence, 18 rows, 0 errors |
| `cleanup.ps1 -Preview` against the live deployment | Listed exactly the 16 items and removed nothing |

**Not verified:** the same run with Reader removed; a person who is not listed being refused a token; `cleanup.ps1` actually removing a deployment (its
behaviour is tested against stand-ins in `tests/unit/test_cleanup_script.py`). Its limit: an app registration that takes
longer than a minute to appear in the directory's recycle bin would be reported gone and stay there for 30 days.

## Ran for the web page (2026-12-26)

Run on the owner's Windows 11 computer with made-up data only. Nothing was deployed or released.

| What | Result |
| --- | --- |
| Tests, in 12 groups at the same time, coverage combined | 3,126 passed, 103 skipped, 76 failed; coverage 99% (floor 96%) |
| The 76 failures | The same as before the change: `test_publish_images.py` and `test_check_versions.py` need a Linux `bash` that this computer does not have |
| `ruff check`, `ruff format --check`, `check-lockfiles.sh`, `check-docs-governance.py` | Clean |
| `pytest tests/contract -m azmcp` | The stdio contract with the real Azure MCP Server 3.0.0 passed; the two HTTP ones cannot run on Windows (`os.killpg`) |
| `terraform fmt`, `validate`, `test` | Clean, valid, 23 passed |
| `docker build` of the appliance image | Built |
| The page in Microsoft Edge, sign-in off | Read, draft, accept, broken rules, search, answer a review: all worked; no message in the browser's console |
| The same with a stand-in for Microsoft Entra, phone size, dark | Sign-in with PKCE, reload, sign-out, expiry and "not on the list" handled; no token in the browser's storage; no sideways scrolling |
| Two subscriptions, one of which cannot be read | The page names what did not come back; the rules that needed it are not shown as holding |
| Independent review of the change (reading only, by a separate AI agent) | No way around the sign-in found. It found 13 faults, mostly verdicts that could be wrong or stale; 12 are fixed with this change, the other is below |

**Not verified by this run:** a sign-in to the page with the real Microsoft Entra; the page on a deployment; `terraform apply`
of the new redirect address and settings; browsers other than Edge. The first three were done later the same day: see
"Ran for release 0.3.0 on the deployment" below.

**Known limits:** a reason typed into a review is lost when the sign-in runs out before it is sent. A decision that is
still broken after its review was answered opens a new review at the next check. The page is served from memory like the
ledger: a restart empties what it shows.

## Ran for release 0.3.0 on the deployment (2026-12-26)

The release was published and the owner's development deployment was updated to it. No real identifier, address or host
name is recorded here.

| What | Result |
| --- | --- |
| Release [`v0.3.0`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases/tag/v0.3.0) | [`publish-core.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52059307546) and [`publish-images.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52059307538) succeeded on the tag |
| The image | `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:97baa7c0708d445ca9fe886b1a39e439416afe5c30865600ab2f04c8051bc7a7` |
| `terraform apply` | `0 added, 2 changed, 0 destroyed`, the page's redirect address and settings included |
| `/api/health` | Version 0.3.0, `auth: entra`, `azureConnectivity: http-managed-identity` |
| Without a sign-in | The page's files 200; `/api/page` and `/mcp` 401 |
| The page in Microsoft Edge | Loaded with no message in the browser's console, and reached Microsoft's sign-in screen with no `AADSTS` error (Microsoft Entra's error codes) |
| `scripts/cloud_crawler.py read` | 18 readings, 0 errors: 6 resource groups, 7 recommendations, 0 retirements, 4 policies, 1 subscription |
| A person signing in to the page | **The owner's statement, not something observed here:** the owner signed in to the live page with the real Microsoft Entra and said it works. Nothing more specific was reported |

**Not verified:** making a decision or answering a review on the live page (nobody reported trying it); browsers other than
Edge (which one the owner used is not known); the same run with Reader removed; a person who is not listed being refused a token; `cleanup.ps1` actually removing a
deployment.

## Ran for the fuller web page, the kept records and the timed reading (2026-12-26)

Run on the owner's Windows 11 computer with made-up data and stand-ins only. Nothing was deployed or released, and none of
it has read real Azure.

| What | Result |
| --- | --- |
| Tests, in groups at the same time, coverage combined | 3,371 passed, 103 skipped, 76 failed; coverage 99% (floor 96%) |
| The 76 failures | The same as before the change: `test_publish_images.py` and `test_check_versions.py` need a Linux `bash` that this computer does not have |
| `ruff check`, `ruff format --check`, `check-lockfiles.sh`, `check-docs-governance.py` | Clean |
| `pytest tests/contract -m azmcp` | 3 passed with the real Azure MCP Server 3.0.0, no Azure sign-in |
| `terraform fmt`, `validate`, `test` | Clean, valid, 29 passed (mocked providers) |
| The container image, built and started with 1 GB of memory | `/api/health` and the page answered; a decision saved to a file was still there after a restart |
| The page in Microsoft Edge, sign-in replaced by a stand-in, desktop and phone size, light and dark | Every screen walked through; no message in the browser's console and no sideways scrolling |
| Memory while saving records | At 32 MB of records, 350 MB of the container's 1 GB; at 64 MB, 609 MB. Hence the 32 MB limit |
| Independent reviews (reading only, by separate AI agents) | Four rounds. The first two found 12 faults in the page and 8 in how the records are kept; a second look at the fixes found 8 more, one of which could hide a broken rule from someone whose reader sees only some resource groups; a look at those fixes found 5, one of which could close a broken rule only because its uploaded file had run out. All 33 are fixed with this change, each with a test where one was possible. The last 5 fixes were tested but not reviewed again |

**Not verified:** any of the new parts on a deployment; keeping records in real Azure Storage under the managed
identity; a timed read of real Azure; how long the longer read takes on a large subscription; browsers other than Edge.

**Known limits:** with Reader on some resource groups only, no rule about that subscription is ever shown as fully checked.
Azure's own list carries no settings, so rules about settings need an uploaded inventory, and count only
until it expires. The records are one file read and written whole, so this suits one team, not many.

## Ran for release 0.4.0 on the deployment (2026-12-27)

The release was published and the owner's development deployment was updated to it, with `keep_records = true` and
`read_every_hours = 12`. No real identifier, address or host name is recorded here.

| What | Result |
| --- | --- |
| Release [`v0.4.0`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases/tag/v0.4.0) | [`publish-core.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52069398392) and [`publish-images.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52069398393) succeeded on the tag; the release has its four files |
| The image | `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:65435f6279a2f676faa0044b7fc342c6a07b3997109c77206d1be25fe62b728e` |
| `terraform apply` | `4 added, 1 changed, 0 destroyed`, as the plan said: the storage account, its container, the rule that drops older versions, the appliance's role on the container, and the appliance itself |
| `/api/health` | Version 0.4.0, `auth: entra`, `kept: azure-storage`, `saveFailed: false` |
| Without a sign-in | `/api/page` and `/mcp` 401 |
| The page in Microsoft Edge | Loaded with no message in the browser's console, and reached Microsoft's sign-in screen with no `AADSTS` error |
| The first start | The identity could reach the new storage at the first try; no extra restarts were needed |
| The timed read | Started by itself right after the start: 14 calls to Azure MCP in about 15 seconds, 57 readings in 10 pieces of evidence, 0 errors, then saved |
| A restart of the running revision | The records were found and loaded: the same 10 pieces of evidence, by their ids. It did not read Azure again, because the last timed read was minutes old |
| `scripts/cloud_crawler.py read` | 56 readings, 0 errors: 1 subscription, 7 resource groups, 34 resources, 10 recommendations, 0 retirements, 4 policies |

The run also showed that `scripts/cloud_crawler.py read` put Advisor's recommendations under the heading for retirements,
because it still expected Advisor to be asked twice. That is fixed after the release (the script is not part of the image).

**Not verified:** anything on the live page behind the sign-in in this version; a decision (not only evidence) surviving a
restart in Azure Storage; the second timed read, due 12 hours later; the read on a large subscription; browsers other than Edge.

## Ran for removing the deployment (2026-12-27)

The owner asked for the development deployment to be removed, a few minutes after the run above. This was the first real
run of `cleanup.ps1`.

| What | Result |
| --- | --- |
| `cleanup.ps1 -Preview` | 23 items; the resource group held nothing else, and the ledger held no decision |
| `cleanup.ps1 -Yes`, first run | Removed 21 items, then stopped with exit code 1. Entra had refused to delete one service principal: "the backing application's identifierUris changed concurrently". The Container Apps environment alone took 22 minutes |
| `cleanup.ps1 -Yes`, second run | Continued from its note, removed the last 2, emptied the recycle bin and confirmed everything: exit code 0 after 72 seconds |
| Asked separately, by ids noted before the removal | The resource group does not exist; no resource with the deployment's tag or names is left in the subscription; none of the three registrations, their service principals or the two managed identities exists, in the directory or its recycle bin; none of them holds a role; no deleted log workspace is kept; the address no longer answers |
| Kept by Azure | The deleted storage account is still in Azure's list of deleted accounts, from which an administrator may be able to recover it for up to 14 days |

The clash is fixed in the Terraform code: each service principal is now removed before the URI of its registration.

**Not verified:** that fix against the real Entra, which takes another deployment and its removal.

## Ran for release 0.4.1 (2026-12-27)

Fixes only. Nothing was deployed: there is no deployment since the removal above.

| What | Result |
| --- | --- |
| Release [`v0.4.1`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/releases/tag/v0.4.1) | [`publish-core.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52092014832) and [`publish-images.yml`](https://github.com/saulpatinojr/HCW-CloudCrawler_App/actions/runs/52092014801) succeeded on the tag; the release has its four files, and `gh attestation verify` accepted the wheel |
| The image | `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:298911ed8d45443ff145cd748f842d8989569bce3a67bd20611f1d60a466bdc0` |
| The spreadsheet files in Microsoft Excel, before the release | 13 hostile names in each of the two files, opened with a comma and with a semicolon as separator. With a semicolon the old code's files ran 2 formulas each, the new code's none; with a comma none ran in either |

**Not verified:** the spreadsheet files in LibreOffice or any other program; the image on Azure; the clean-up fix against
the real Entra (see above). The image scan of this release warned about two vulnerabilities in the base image's SQLite library that have
no fix: CVE-2026-154739 and CVE-2026-154740. They were reviewed afterwards, on 2026-12-27; the reasons are in
`.trivyignore.yaml`.

## Ran for removing the self-merging pull request rehearsal (2026-12-30)

Files removed and four small edits; no code that the appliance or the engine runs changed. Run on Windows with the
computer's own Python 3.15.2 and pytest 9.2.0, without `uv sync`, so only the checks that need no installed packages ran.

| What | Command | Result |
| --- | --- | --- |
| Workflow rules, runtime set-up and uv pins | `python -m pytest -q --noconftest tests/unit/test_workflows.py tests/unit/test_workflow_runtime_setup.py tests/unit/test_check_uv_pins.py` | 1263 passed, 1 failed: `test_a_version_file_is_read_only_inside_the_checkout_and_by_its_usual_name` makes a symbolic link in a temporary folder of its own, which Windows refused here (`WinError 1314`); it reads none of the changed files |
| Release version guard | `python scripts/check-release-version.py` | `release version consistent: 0.5.0` |
| Image pins | `bash scripts/check-versions.sh` | Both lines `ok` |
| The two edited YAML files parse | `yaml.safe_load` on `.github/workflows/ci.yml` and `.github/dependabot.yml` | Both parsed |
| Who used the action | `git grep "self-merging-pr"` over `.github/workflows` | Only the removed rehearsal named it |
| Run history of the rehearsal | `gh api repos/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/rehearse-self-merging-pr.yml/runs` | Two runs ever, both on 2026-10-25, both successful |

**Not verified:** `actionlint`, `zizmor`, `yamllint`, `ruff` and the full test suite (none is installed on this computer;
they run in CI on the pull request). Whether Dependabot still reads the workflows after `directories` became
`directory: "/"` shows only on its next weekly run.

## Ran for the workflow concurrency groups and job time limits (2026-12-30)

Three workflows got a `concurrency` block and six jobs got `timeout-minutes`; `codeql.yml` and `image-scan.yml`, whose
older block let a newer run cancel a run on `main`, got the same rule; no code that the appliance or the engine
runs changed. Run on Windows with the computer's own Python 3.15.2, pytest and PyYAML, without `uv sync`, so only the
checks that need no installed packages ran.

| What | Command | Result |
| --- | --- | --- |
| Job durations the limits come from | `gh api repos/saulpatinojr/HCW-CloudCrawler_App/actions/workflows/ci.yml/runs?per_page=30` and each run's `/jobs`; the same for `security.yml` | 30 runs each (2026-12-27 to 2026-12-30). Longest successful run: `lint` 26 s, `test` 141 s, `contract` 35 s, `image` 58 s, `secret-scan` 12 s, `pip-audit` 27 s |
| Every workflow file parses | `yaml.safe_load` on the eleven files under `.github/workflows` | All parsed; 0 workflows without `concurrency`, 0 jobs without `timeout-minutes` |
| Workflow rules | `python -m pytest -q --noconftest tests/unit/test_workflows.py tests/unit/test_workflow_runtime_setup.py tests/unit/test_publish_images.py tests/unit/test_register_expiry.py` | 1275 passed, 93 failed. `main` without this change: 1269 passed and the same 93 failed. The six more passes are the new tests |
| Unit and security suites | `python -m pytest -q --noconftest --continue-on-collection-errors tests/unit tests/security` | Before `codeql.yml` and `image-scan.yml` were changed: 1666 passed, 124 failed, 20 errors; `main` without this change: 1662 passed and the same 124 failures and 20 errors. After: 1666 passed, 126 failed, 20 errors. The two more failures (`test_a_redirect_is_not_followed_so_the_token_stays_here`, which starts a local server, and `test_the_protect_main_payload_is_the_live_policy`, which asks GitHub) both passed when run on their own straight afterwards |
| Required checks | `gh api repos/saulpatinojr/HCW-CloudCrawler_App/rulesets/25778314` | `lint`, `test`, `contract`, `pip-audit`, `secret-scan`, `image`, `terraform`; no job is renamed |

The failures and errors are this computer's, not the change's: the 20 errors are test files that import packages not
installed here; 122 failures are tests that run bash scripts or start the appliance (`test_publish_images.py`,
`test_check_versions.py`, `test_image_scan.py`, `test_startup_refusal.py`); one creates a symbolic link, which Windows
refuses without administrator rights (`test_a_version_file_is_read_only_inside_the_checkout_and_by_its_usual_name`).

**Not verified:** `actionlint`, `zizmor`, `yamllint`, `ruff` and the full test suite with its coverage gate (none can run
on this computer; they run in CI on the pull request). How GitHub groups and cancels real runs shows only after the
merge: two pushes to one pull request, and two merges close together. A time limit counts from when a job starts on a
runner, not from when it is queued.
