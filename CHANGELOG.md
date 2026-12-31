# Changelog

All notable changes to this repository are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) where it versions
anything.

Add an entry under **Unreleased** in the same pull request as the change.
Several open pull requests collide on this section, so when two are open at
once, merge one before rebasing the next.

## [Unreleased]

### Added

- **A change that would break the lab edition now fails here, before the release.** The lab edition
  (`HCW-CloudCrawler_AddOn`) installs the engine from a public release, and a release cannot be taken back. Until now
  nothing here compared all the names it relies on with the last agreed version, so a renamed function or a removed field
  could go out and be noticed only by the lab edition's own tests. A new test,
  `packages/cloud-crawler-core/tests/test_public_surface.py`, compares what the lab edition uses (functions, their
  parameters, the fields of its data models, a few fixed values and the detector ids) with a committed copy
  (`snapshots/public-surface.json`). When they differ it names each difference and says what to do: change the engine
  back, or, if the change is meant, run `uv run python packages/cloud-crawler-core/tests/test_public_surface.py`,
  review the diff and commit it. The engine itself does not change.

### Changed

- **Workflow runs no longer get in each other's way, and no job can hang for hours.** `ci.yml`, `security.yml` and
  `dependency-review.yml` now have a `concurrency` block (the setting that says which runs may not run at the same
  time), so every workflow has one. A newer push to a pull request cancels the older run for that pull request. A run
  on `main` is in a group named after its commit, so the next merge can never cancel it or take its place. A scheduled
  run waits its turn. The six jobs that had no `timeout-minutes` (`lint`, `test`, `contract` and `image` in `ci.yml`,
  `secret-scan` and `pip-audit` in `security.yml`) now have one; without it a job that hangs runs for GitHub's default
  of six hours. They get 5 or 10 minutes, about three times their longest successful run in the last 30 runs or more.
  `codeql.yml` and `image-scan.yml` had an older block in which a newer run cancelled any run on the same branch, so a
  merge cancelled the CodeQL analysis of the merge before it; they now follow the same rule.
  The release workflows already had both and are unchanged. No job is renamed, so the required checks are the same.
  `tests/unit/test_workflows.py` holds the blocks and the limits. `VALIDATION.md` has what was run.
- **The logo file no longer carries an embedded file-credential record.**
  `src/cloud_crawler_appliance/web/files/logo.svg` held a C2PA record that the tool that saved it had added. Only that
  metadata is gone: the drawing is the same, and the file goes from 8.3 KB to 0.6 KB. No behavior changes.
- **The README pictures have the new HCW app look.** The banner (`.github/assets/banner.svg`) is redrawn in Cloud
  Crawler's own green, with the Raincloud logo and the Figtree lettering, and it follows the reader's light or dark
  setting. The banner's description and the badge colors follow. No behavior changes.

### Removed

- **The rehearsal of the self-merging pull request is removed, with the action it rehearsed.**
  `.github/workflows/rehearse-self-merging-pr.yml` was a hand-started test of `.github/actions/self-merging-pr`, a
  composite action (a set of steps kept in the repository for workflows to share) that opens a pull request with a
  GitHub App token and lets it merge itself. No workflow in this repository ever used the action, and the rehearsal last
  ran on 2026-10-25, so both are deleted, along with the file the rehearsal wrote (`.github/rehearsal.txt`) and
  `.github/zizmor.yml`, whose one entry was an exception for the rehearsal. The `lint` job's zizmor step now reads
  `.github/workflows` alone, Dependabot's `github-actions` updates read the repository root alone, and the workflow list
  in `tests/unit/test_workflows.py` follows. The earlier entries about the action stay as history. The copy in the
  Migrate Orchestrator App stays, because its weekly `rules-refresh.yml` uses it. To bring it back, copy the action and
  the rehearsal from that repository.

### Fixed

- **The release job no longer says "nothing was made public" when it cannot know.** `scripts/release-publish.py` sends one
  request that makes the draft public. If GitHub's answer was lost, the script said that nothing was public and to delete
  the release, although it could be public already; an answer a moment old also failed the job. Now it reads the release
  again for up to about two minutes and goes by what it shows. If it still cannot tell, it says the release may be
  public, and to delete only an entry marked "Draft". It says the same when it stops before its own request, because a
  person can press Publish on the draft while the script waits. That matters more since GitHub's immutable releases setting (which
  locks a published release) is on: the tag of a deleted release can never be used for a release again. Three smaller
  changes in the same script: before it publishes, it checks that the tag still points at the commit that was built
  (`--source-digest`); a file for which GitHub reports no sha256 now stops the release instead of printing a notice;
  and the hint about workflow permission appears only for a real HTTP 403 or 404. The `release` job may now take 25
  minutes, so that it is not cut off while the script waits. The README gives one rule (a published release is never
  deleted; ship the next version) and the commands to check a public release by hand. The files of a release and their
  names are the same.

## [0.5.0] - 2026-12-28

Release 0.5.0 of the App edition and of the engine `cloud-crawler-core`. The web page gets the look that the Hybrid Cloud
Works website and every HCW app now share: the Raincloud logo, Cloud Crawler's own green and the Figtree font. The engine and
every verdict are the same as in 0.4.1, and no setting changes.

### Changed

- **The web page has the new HCW app look.** Cloud Crawler's own green, the Raincloud logo, the Figtree font and a bar of
  places at the side, which stands along the foot of a phone. The colors come from `theme.css`, the design file that
  every HCW app shares. What the page does and says is unchanged, except that "What it found" is "Found" in the bar. The
  page's browser policy now lets it load its own font and logo (`font-src 'self'`, `img-src 'self'`), and still nothing
  from anywhere else.

- The appliance's libraries move to `fastapi` 0.168.4, `httpx2` 2.18.2 and `mcp` 2.4.1.

### Security

- Two new flaws in SQLite's full-text search, CVE-2026-154739 and CVE-2026-154740, are reviewed and accepted until
  2027-01-15 in `.trivyignore.yaml`. SQLite comes with the base image, has no fixed Debian package yet, and is not used by
  the appliance; a new test fails if its source starts to use it.

## [0.4.1] - 2026-12-27

Release 0.4.1 of the App edition and of the engine `cloud-crawler-core`: fixes only. A name can no longer run as a
formula in a downloaded spreadsheet on a computer that separates lists with semicolons, and removing a deployment and
listing what was read work as they should.

### Fixed

- Removing a deployment no longer lets two deletions touch the same app registration at once. Microsoft Entra refused one
  of them on 2026-12-27, so `cleanup.ps1` stopped and had to be run a second time. `cleanup.ps1` now also says that
  removing takes up to half an hour, and no longer says that deleted records can never be recovered.
- `scripts/cloud_crawler.py read` lists all of Azure Advisor's recommendations under one heading and retirements under
  their own. It had put four of the five kinds of recommendation under "Services retiring". It also shows the resources
  under a plain heading, and says correctly whether what was read survives a restart.
- The two spreadsheet downloads (`findings.csv` and the page's **Download this list**) no longer let a name run as a
  formula on a computer whose list separator is a semicolon (seen in Excel). There a spreadsheet starts a new cell
  after every semicolon or line break inside a name, and only the start of a whole cell was guarded. Text that would
  start a formula now gets an apostrophe in front in those places too, and after a tab. The engine writes
  `findings.csv`, so the AddOn
  gets this when it adopts this release.

## [0.4.0] - 2026-12-27

Release 0.4.0 of the App edition and of the engine `cloud-crawler-core`. The web page offers everything the engine can
check, the appliance can keep its records across a restart and read Azure by itself on a timer, and a broken rule is
closed only when something was read that shows it is gone.

### Added

- **The web page does much more.** It offers all fifteen kinds of rule with forms for their values, scope and severity;
  takes an inventory file (a Resource Graph export, a Terraform state or a plan); edits a draft, replaces or retires a
  decision, and copies one to and from a file; shows each decision's score over time; downloads a report; filters what
  was found; and has a Settings page that says how the appliance is set up and what it holds.
- **Five new detectors:** `https-only`, `tls-minimum`, `customer-managed-key`, `type-allowed` and `name-pattern`. The
  first three read settings, so they need an uploaded inventory; the last two also answer from a read of Azure.
- **Four new tools:** `detector_list`, `adr_retire` (for a person), `drift_history` and `report_bundle`. `adr_create`
  takes `supersedes`, and `drift_list` says until when each verdict counts (`countsUntil`).
- **A read of Azure now lists the resources in every resource group**, asks Advisor about all five of its categories
  (not only high-impact reliability), and looks two years ahead for retirements instead of 180 days. It makes more calls, so it takes longer.
- The report has a `findings.csv`.
- **The records can be kept across a restart.** `CC_RECORDS_FILE` keeps them in a file on this computer;
  `CC_RECORDS_BLOB_URL` with `CC_RECORDS_IDENTITY_CLIENT_ID` keeps them in Azure Storage, reached with the appliance's
  managed identity and never with a key. Records that exist but cannot be read stop the start-up instead of being
  replaced, and two copies running at once add to each other's records or refuse, but never overwrite. With neither
  setting they stay in memory, as before.
- **Azure can be read on a timer.** `CC_READ_EVERY_HOURS` reads the subscriptions in `CC_WEB_SUBSCRIPTION_IDS` every so
  many hours and checks every accepted decision. Off by default.
- The deployment has `keep_records` (a storage account without keys, and access for the appliance's identity to its one
  container) and `read_every_hours`. Both are off by default.
- `/api/health` says where the records are (`ledger.kept`) and whether the last save failed (`ledger.saveFailed`).
  `/api/page` also gives `readEveryHours`, `lastTimedRead`, `kept`, `evidenceTtlHours` and `version`.
- Engine: `InMemoryLedger` has `dump`, `load` and `prune`. When the records are kept, pruning leaves the findings of each
  decision's last two checks, and drops evidence that expired over a week ago and that nothing kept or open cites.

### Changed

- **A resource that was deleted stops counting** once a later whole reading of its subscription saw its resource group
  but not the resource, instead of counting until the upload that named it expires. When the whole resource group is
  gone it still counts until then: a group that is not in the list may also be one the reader may not see.
- **When Azure may be read in part only, the app says so.** With Reader on some resource groups of a subscription, Azure
  lists those as if there were no others. The deployment now tells the appliance where that is so
  (`CC_PARTLY_READ_SUBSCRIPTION_IDS`), and no rule about such a subscription is shown as fully checked.
- **More answers are `unknown` instead of `supported`:** when no evidence describes a subscription in the decision's scope,
  and when an uploaded Resource Graph export was cut short by Azure's page limit.
- A broken rule is also closed when a later reading shows that the problem is no longer there: a deleted resource, an
  Advisor recommendation that went away. It stays open when what showed it only became too old. Two recommendations about one resource are two problems, each asked about.
- Anything uploaded that is nested more than 100 levels deep is refused (`too_large`), whatever its kind.
- A review that a person declined is asked again only when something new breaks.
- When two uploads disagree on whether a resource is in a decision's scope, the newer one counts.
- Name filters in a decision's scope ignore letter case, as Azure does. `review_list` gives the newest first.
- When two copies both changed the same decision, the copy that saves second keeps the saved one and says so
  (`ledger.changesOverruled` in `/api/health`, and a notice on the page). A save that failed is tried again every
  minute. Records over 32 MB are refused.
- `collection_run_azure` answers `overloaded` at once when another read is going, instead of waiting a few seconds first.

## [0.3.0] - 2026-12-26

Release 0.3.0 of the App edition and of the engine `cloud-crawler-core`. The appliance gets a web page and can be opened
to its owner's own address, and the engine no longer takes what nobody read for "nothing found".

### Added

- **A web page.** Open the appliance's address in a browser to read the subscription, see what Azure said, make
  decisions from it and answer reviews (ADR 0010). With sign-in off it is there on this computer only. With sign-in on
  it needs `CC_WEB_CLIENT_ID`; `CC_WEB_SUBSCRIPTION_IDS` lists the subscriptions it offers. The deployment sets both
  when the appliance is open to an address, and `terraform output web_page` prints where it is. The page keeps the
  sign-in in the browser tab's memory only.
- `drift_list` takes `latestOnly`, and its answer also says when the newest check ran and how it scored, overall and for
  each claim (`evaluatedAt`, `summary`, `byClaim`).
- `review_decide` takes `seenEvidenceIds`. A later check can update an open review; with this, an answer given to an
  older version of it is refused.
- **A deployment can be opened to your own address.** `appliance_allowed_ip_ranges` lets the listed public addresses
  reach the appliance, and nobody else; sign-in is still required, and a range wider than /24 is refused. It replaces
  `appliance_external_enabled`, which could never be switched on. The Azure MCP container stays closed (ADR 0009).
- **A command to use it.** `uv run scripts/cloud_crawler.py read` signs you in with your browser, has the appliance read
  the subscription and prints what it found. It holds no secret and keeps the sign-in encrypted.
- **One command removes a deployment.** `infrastructure/terraform/appliance-azure/cleanup.ps1` removes everything
  Terraform recorded, empties the two app registrations out of the directory's recycle bin, and then asks Azure and
  Entra whether each item is gone. If it stops part-way, the next run finishes the rest. `-Preview` changes nothing. How to use it is in `infrastructure/README.md`.
- **The deployment can create the appliance's own sign-in registration** (`sign_in.tf`), for the people listed in
  `sign_in_user_object_ids` only, so that it is removed with everything else. Setting `appliance_auth_audience` still
  uses a registration the owner made. It holds no password and no certificate.

### Changed

- Removing the deployment also removes its Log Analytics workspace for good, instead of keeping it recoverable.
- **One open review per broken decision (engine).** Checking again updates the open review instead of adding a copy. One
  that a person has answered is left alone, and a later check that is still broken opens a new one.

### Fixed

- **A fixed recommendation no longer counts as broken (engine).** Only the newest reading of each question is judged;
  before, a recommendation Azure had already closed kept its decision broken for up to a day.
- **What was not read no longer counts as "nothing found" (engine).** These are now `unknown`, which lowers coverage and
  never the score: a question no query asked, a subscription in scope that did not answer, an answer that was cut
  short, a retirement window longer than the query looked ahead, and a recommendation with no status.
- **A recommendation two queries return is counted once (engine).**
- **`policy-assignment-present` finds an assignment at a management group, and one at the subscription when the decision
  names resource groups (engine).** Both were reported as missing.

## [0.2.1] - 2026-12-26

Release 0.2.1 of the App edition and of the engine `cloud-crawler-core`. It fixes the App's reading of real Azure
MCP Server answers, and is the first version meant to be published as an image. The engine's code is the same as in
0.2.0 apart from the version constant.

### Fixed

- **A collection run against real Azure stored nothing and said "ok".** Azure MCP Server 3.0.0 leaves
  `structuredContent` empty and answers with one JSON text (`status`, `message`, `results`); the appliance read only
  structured content, so every tool was recorded as `ok` with 0 rows. It now reads `results` from that text, treats a
  status outside 2xx as `tool_error`, and records an answer it cannot read rows from as `tool_error` instead of an
  empty success. The engine is unchanged, so nothing here reaches the AddOn.

### Changed

- **The deployment code follows the HCW naming convention and tag standard.** The resource group is
  `rg-cont-cc-<environment>-<region>` (it was `rg-cc-appliance-<environment>-<region>-01`; nothing was ever deployed
  under that name), every resource carries the seven standard tags, and `environment` accepts only the convention's
  words. A Terraform test holds every name, the tags and the single resource group.

- **The README opens with a banner and a visual overview.** A new SVG banner, `.github/assets/banner.svg` (the Cloud
  Crawler amber of the Hybrid Cloud Works family), sits above status badges for the `ci`, `security` and `CodeQL`
  workflows. The opening sections were rewritten: why the appliance exists, the five records it keeps, a Mermaid
  diagram of how evidence, decisions and detectors meet, why Azure MCP Server is pinned at 3.0.0, how identity works
  without a secret, what of the hosted run (ADR 0008) is built today and what is not, tables of the detectors and the
  fifteen MCP tools (names read from `mcp_server.py`), the quick start, and how this App and its lab edition differ.
  The operating reference below them (settings, sign-in, the real-tenant check, both release procedures) is unchanged,
  so the tests that read it still pass. Nothing in the code changes.

- **The AddOn's running note about this repository is now `UPSTREAM.md`.** On 2026-12-21 the owner approved moving the
  add-ons' own documentation to the HCW documentation site, as this repository's moved on 2026-12-20. The AddOn
  (`HCW-CloudCrawler_AddOn`) kept its note about what reaches it from here, but moved it from `docs/whats-new-upstream.md`
  to `UPSTREAM.md` at its root. `CLAUDE.md` ("Keep the AddOn informed"), the pull request template, the Copilot
  instructions and the release steps in `README.md` now name the new file. Older entries below that name the old path
  are history. Nothing in the engine, the appliance or the workflows changes, so the AddOn's note needs no entry for
  this; the AddOn records the move itself.

- **The documentation moved to the HCW documentation site, and this repository keeps no `docs/` folder** (owner
  decision 2026-12-20: "the wiki does not exist anymore and /docs should not [be] documentation"). The twelve guide
  pages (product overview, architecture, security, known limitations, quick start, installation, configuration,
  deployment, Deploy to Azure, operations, testing, troubleshooting) and the eight decision records with their template
  are now at [docs.hybridcloudworks.com/apps/cloud-crawler](https://docs.hybridcloudworks.com/apps/cloud-crawler/),
  written in the `docs/apps/cloud-crawler/` folder of the website repository, with a decision log of the owner's
  decisions. Their text moved unchanged apart from the links, and from the Testing and Troubleshooting pages losing
  the documentation-site build step described next. New decision records are written there (next number 0009). What
  changed here:
  - *`docs/` is gone* (22 files). Every link to it in `README.md`, `CHANGELOG.md`, `VALIDATION.md`,
    `CONTRIBUTING.md`, `infrastructure/README.md`, `NOTICE`, the pull request template, `ci.yml` and the Terraform
    comments now points at the site page. Older entries below that name a `docs/...` file in code style are left as
    they were written: they say where the file was at the time.
  - *The GitHub Pages site is retired*: `.github/workflows/pages.yml`, `scripts/build-pages.py`,
    `tests/unit/test_build_pages.py`, the `docs` dependency group (`markdown-it-py`, still in `uv.lock` because other
    packages need it) and the `_site` ignore lines are removed, so there is one place to read the documentation. Pages
    is still turned on in the repository settings (checked 2026-12-20), so the last published copy stays online,
    going stale, until the owner turns Pages off at https://github.com/saulpatinojr/HCW-CloudCrawler_App/settings/pages.
  - *A new check refuses documentation here*: `scripts/check-docs-governance.py` fails on any file under `docs/`, on
    Markdown outside the short list in `CLAUDE.md` ("Documentation model"), and on a relative link in those files that
    points at nothing. `tests/unit/test_docs_governance.py` runs it on the repository in the `test` job and proves each
    failure on a made-up tree. The pattern is the Cloud Assessor App's check of the same name.
  - *Two tests read only the files that stay*: `test_http_host.py` and `test_auth_hardening.py` used to check that
    settings and error codes were written in `docs/configuration.md`, `docs/troubleshooting.md`,
    `docs/known-limitations.md`, `docs/operations.md` and ADR 0004. They now check `README.md`, `.env.example` and
    `VALIDATION.md` only; `CLAUDE.md` says a change that makes a site page wrong updates it in a website pull request.
  - `CLAUDE.md` gains a "Documentation model" section; `README.md` gains "Where the documentation lives" in place of
    "The documentation site". Nothing in the engine, the appliance or the image changed, so the AddOn's
    `docs/whats-new-upstream.md` gets a note only about where the decision records are now.

### Security

- **Three locked Python packages move to releases that fix published flaws** (reported by a third-party dependency
  scanner on 2026-12-21). `starlette` 1.9.0 → 1.11.2 (1.11.2 stops a route pattern with two parameters in one path
  segment from backtracking, a denial-of-service fix; 1.11.1 anchors route patterns to the true end of the path),
  `python-multipart` 0.0.32 → 0.0.37 (pulled in by `mcp`; the scanner reports a path traversal in the older release),
  and `urllib3` 2.8.0 → 2.8.1 (three high-severity fixes listed in urllib3's changelog, among them a denial of service
  on chunked responses; here `urllib3` is only in the development tools, through `pip-audit`). `uv.lock` was
  regenerated with `uv lock --upgrade-package` using the pinned uv 0.13.8, and `requirements.lock.txt` with
  `scripts/export-lockfiles.sh`. No route here uses two parameters in one segment, so no route changes behaviour. The
  scanner's other findings in this repository were checked and need no change: the infrastructure findings in
  `samples/sample-resource-graph.json` and `samples/terraform/sample-estate.*.json` are the fictional estate the drift
  detectors are meant to find faults in. Nothing here reaches the AddOn, which locks its own dependencies.

- **The two high-severity findings the image scan reported are decided and guarded** (found by the
  `publish-images.yml` dry run of 2026-12-18). Debian 13 marks both `no-dsa`, so no Debian update is coming for either,
  and neither package can leave the image: `libsqlite3-0` is needed by the essential `util-linux` (through
  `liblastlog2-2`), and `dpkg` is itself essential. Both flaws are in programs this image does not have, so both are
  accepted in `.trivyignore.yaml` with that reason:
  - *CVE-2026-119586, `libsqlite3-0`:* the flaw is in the `sqlite3` command-line shell, which is not installed.
    Reviewed with the other SQLite entries on 2027-01-15.
  - *CVE-2026-91094, `dpkg`:* the flaw is in `dpkg-source`, which comes with `dpkg-dev`, not installed. Reviewed on
    2027-01-23 with the older entries.
  - *CVE-2026-146838, `libc6` and `libc-bin` (glibc), found by the next dry run (run 50315776231):* the overflow needs
    an active locale with the CP1255 character set, which only `yi_US` uses; the image has no compiled locale besides C, C.utf8 and POSIX.
    Accepted until 2027-01-23; the C library cannot leave the image. Proof 4c checks that no `yi_US`, CP1255 or CP1258
    locale is ever present, and fails if `locale -a` cannot be run.
  - New proof 4b in `scripts/image-proofs.sh`, also made by `ci.yml`'s image job on every pull request: neither a
    `sqlite3` program nor `dpkg-source` is in the image, so the reason for each entry stays true.
- **Proof 4c now also stops a CP1258 or lower-case `yi_us` locale setting.** Its check of `LANG`, `LC_ALL` and
  `LC_CTYPE` matched only `yi_US` and CP1255, although its `locale -a` check already covered CP1258 and any letter case.
  Both copies (`ci.yml`'s image job and `scripts/image-proofs.sh`) now match `yi_US`, CP1255 and CP1258 in any letter
  case, so the register entry for CVE-2026-146838 says what the check really does. New tests run the check itself
  against a stand-in `locale` for each case, and show that the old pattern let three of them through.

### Added

- **A weekly reminder before an accepted-risk entry is due.** The new workflow `.github/workflows/register-expiry.yml`
  reads `.trivyignore.yaml` every Monday at 03:41 UTC (and on **Run workflow**). When an entry's review date is within
  14 days, or already past, it opens one issue labelled `image-scan-register` that lists the entries and says what to
  do; it never opens a second while one is open. It fails (a red run) if the register is missing, unreadable or empty.
  An entry passes only with a `YYYY-MM-DD` date and a `CVE-` or `GHSA-` id, so nothing else from the file reaches
  the issue, and the issue says to close it in the pull request that removes the entries or moves their dates.
  It uses only the built-in `GITHUB_TOKEN` (read the code, write issues), so no new credential is involved. GitHub
  turns off a public repository's scheduled workflows after 60 days with no activity, so the register test failing on
  pull requests stays the second safety net. `tests/unit/test_register_expiry.py` pins the file and runs its script
  against the real register and made-up ones with the real `yq` (mikefarah's, as on GitHub's runners), and proves that
  the expression `.expired_at + " " + .id` fails there because `yq` reads the unquoted date as a timestamp.

## [0.2.0] - 2026-12-18

Release 0.2.0 of the engine `cloud-crawler-core` and of the App edition. It holds everything merged since
`v0.1.1`. The version moves from 0.1 to 0.2 because of one new feature, the hosted run
([ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/)): the App can call an Azure MCP
Server 3.0.0 that runs in its own container, over HTTP, signed in with a managed identity (an identity Azure gives
the running program, so no password is stored); a workflow can publish the appliance image; and Terraform code
describes the deployment to Azure. The hosted connection is off by default, image publishing stays switched off
until the owner turns it on, and nothing was deployed.

In short, for someone who uses the engine wheel: the engine's code is the same as in 0.1.1 (one comment changed).
What differs is the package around it: it now needs Python 3.15.2 or later, the wheel and the source archive carry
the MIT licence text, and the release has a fourth file, `cloud_crawler_core-0.2.0.intoto.jsonl` (the provenance
file: signed proof of which workflow, tag and commit built the wheel). The image's base is
`python:3.15.3-slim-trixie`. The entries below were written as each change merged, so "the next release" in them
means this one.

### Added

- **The appliance image can now be published, and the code that deploys it to Azure exists. Both are built and
  neither has been used: no image was published, nothing was deployed, and no call to Azure or Docker Hub was made.**
  This is the second follow-up of
  [ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/). Publishing stays switched off
  until the owner does the steps in the README ("Releasing the image").
  - *A new workflow, `publish-images.yml`.* Started by hand it is a dry run: it builds the image, proves it behaves
    as promised, scans it, and stops, with read-only permissions and no login. Only a pushed version tag publishes,
    and only while the repository variable `DOCKERHUB_ENABLED` is `true`. It signs in to Docker Hub through an OIDC
    connection (a short-lived proof of which repository and tag is asking), so no password or token is stored
    anywhere. It pushes the image by its checksum with no tag, runs the same proofs and scan on that exact image,
    signs it with cosign without any stored key, verifies the signature, and only then adds the tags `v<version>`
    and `sha-<commit>`. The image is `docker.io/hybridcloudworks/img-cc-appliance-app`.
  - *It runs beside the engine release and shares nothing with it.* The same tag still releases the engine wheel
    through `publish-core.yml`. The image workflow never writes to the repository or to the GitHub Release, so the
    release page holds exactly the engine's four files as before, and either workflow can succeed when the other
    fails. **Nothing changes for the AddOn.**
  - *A published version never changes.* Every build picks up that moment's Debian security updates, so building
    the same commit twice gives two different images. Before it builds, the publishing job therefore asks Docker Hub
    whether the version's tag already exists (`scripts/refuse-published-tag.sh`) and stops, changing nothing, when
    it does. It also stops when Docker Hub gives no clear answer: not being able to tell is never read as "not
    published". The version tag is created first and on its own, then the `sha-<commit>` tag. So "Re-run failed
    jobs" after a failure builds a new image (the README says what to remove afterwards), and after the version tag
    exists it is refused.
  - *The first real version tag is the first time the login, the push, the signing and the verification run.* The
    Docker Hub rule trusts version tags only, so a dry run cannot rehearse them. A failure there costs that
    version's image, not the engine wheel.
  - *Four new scripts.* `scripts/refuse-published-tag.sh` is the check above. `scripts/image-proofs.sh` runs an
    image and checks the promises: it refuses to start with a client secret present or without sign-in (and counts
    an image that is still running after sixty seconds as not having refused), runs as user 10001, carries no pip,
    no Node.js and no cloud SDK, and starts on a read-only file system. `scripts/sign-image.sh` and `scripts/verify-signed-image.sh` sign a pushed
    image and check that the signature names this workflow, the tag, the run and the commit.
  - *The pre-tag check knows about the image.* `scripts/pre-tag-check.py` now reads `DOCKERHUB_ENABLED`. When it is
    `true`, the tag is refused unless a dry run of `publish-images.yml` was green on the same commit; otherwise the
    check says the tag publishes no image.
  - *Deployment code, in `infrastructure/terraform/appliance-azure/`.* Terraform that creates one Container Apps
    environment with two container apps (this image, and Microsoft's Azure MCP Server 3.0.0 image, unchanged), each
    reachable only from the other, one copy each, with health probes; two managed identities; the built-in Reader
    role for the Azure MCP identity on the subscriptions the owner lists, and no Azure role for the appliance; and
    the app registration the appliance signs in to the Azure MCP container with, which has no password and no
    certificate. The appliance image must be given by its checksum; a tag such as `latest` is refused. Azure MCP
    Server's usage telemetry stays on, as the owner decided on 2026-12-18, with a variable to turn it off. The
    runbook is [Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/). Only the owner applies it.
  - *The Azure MCP Server image is recorded.* `infrastructure/docker/versions.env` now holds
    `mcr.microsoft.com/azure-sdk/azure-mcp:3.0.0` and its digest, and `scripts/check-versions.sh` fails when the
    deployment code's default differs from it. The arguments that container is started with are a copy of the list
    in `mcp_host/contract.py`, and a test fails when the two differ.
  - *A new check on every pull request, `terraform`.* It formats, validates and tests the deployment code against
    stand-ins for Azure, with no sign-in. It is in the repository's list of required checks, and becomes required on
    GitHub when the owner next applies the `main` ruleset (README, "Branch and tag protection"); until then it runs
    but is not required.
  - *What was not run.* Docker was not available where this was written, so the image was not built there and the
    proofs ran against stand-ins. The workflow has never run on GitHub. Nothing was signed. The Terraform was
    formatted, validated and tested with mocked providers only. [VALIDATION.md](VALIDATION.md) lists every check.
  - ADR 0008 gains a short "Implementation notes" paragraph for four details of the deployment code; no decision
    changes.

- **The hosted connection: the App can call an Azure MCP Server that runs somewhere else, under a managed identity
  (`CC_AZMCP_MODE=http`). Off by default, and not yet run against real Azure.** This is the first follow-up of
  [ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/), the App's side only. Until now
  the App could reach Azure MCP Server (Microsoft's separate program that reads Azure) only by starting it as a child
  process on a developer's computer. Now it can also call one that runs in its own container, over HTTP.
  - *What is new.* The setting `CC_AZMCP_MODE` takes a fourth value, `http`, beside `off` (still the default),
    `recorded` and `stdio` (both unchanged). Six settings go with it: `CC_AZMCP_URL`, `CC_AZMCP_AUTH`,
    `CC_AZMCP_AUDIENCE`, `CC_AZMCP_IDENTITY_CLIENT_ID`, `CC_AZMCP_CONNECT_TIMEOUT_SECONDS` and
    `CC_AZMCP_READ_TIMEOUT_SECONDS`. None is a secret. A bad combination stops the App at start-up with a message that
    names the setting: for example `http` with no address, a plain `http://` address that is not this computer's own,
    or one of these settings left behind while the mode is something else.
  - *How it signs in.* With a managed identity: an identity Azure gives to a running resource, with no password or key
    for anyone to hold. When a run starts, the App asks its own container's identity endpoint for a token that only
    the Azure MCP Server accepts, with one plain HTTP request and no Azure SDK, and sends it with each call. The token
    is kept in memory only and is never written to a log, a file, the ledger, an error message or a response. It is
    not a token for Azure itself. The start-up refusals (`AZURE_CLIENT_SECRET` and the four others) are unchanged; only
    the explanation at the top of `edition.py` was reworded, because "the appliance itself never holds a token" is no
    longer true in this one mode.
  - *When the server cannot be reached, the App says so and makes nothing up.* A run that cannot start answers one of
    five fixed codes (`server_unreachable`, `server_timeout`, `server_auth`, `identity_unavailable`,
    `server_version`) with a sentence for a person, and writes no evidence. When one tool fails in the middle of a
    run, the run records that tool's code and carries on. Two things are tried a second time, once: opening the
    connection, one second later, when nothing answered at all; and a request the server answered `401`, after asking
    for a fresh token (the server refused that request before running anything, so sending it again cannot run a tool
    twice). A tool call is never run twice: one that timed out or lost its connection is not sent again.
  - *What you see.* `GET /api/health` reports `azureConnectivity: http-managed-identity`. It says what is configured;
    it is not a live check. The health document is still flat (`id`, `version`, `edition` at the top level).
  - *The existing rules were tested for the new route:* every log line still goes through the content-free writer
    and carries only a code, a count and a duration; results are still redacted when they are stored, with the hash
    taken first; `collection_run_azure` is still the only tool marked `callsAzure: true`; and a second contract test
    starts the real Azure MCP Server 3.0.0 over HTTP on this computer's own address and compares its tools with the
    same saved list as before. 276 tests were added, and each guard that keeps the token from going anywhere else
    was broken on purpose once to see its test fail.
  - *Nothing waits without limit, and no answer can break a run's record* (added after an independent review of the
    first version). One request, from sending it to the last byte of its answer, may take at most
    `CC_AZMCP_READ_TIMEOUT_SECONDS`, so a server that sends its answer a few bytes at a time is cut off
    (`server_timeout`). The App holds one connection and runs one collection at a time: a second run waits five
    seconds and then answers a sixth code, `overloaded`, which ADR 0008 does not name. An answer the App cannot read
    or store (not valid JSON, nested thousands of levels deep, a number such as `NaN`, or nothing at all) is recorded
    as `tool_error` for that one tool, and the run keeps its record and carries on. A server must report version
    `3.0.0` exactly (build details after a `+` are allowed); before, anything that merely began with `3.0.0` passed,
    in the `stdio` mode too. A server that describes itself in an odd shape is refused.
  - *One behaviour changed in every mode, not only the new one.* When the engine refuses a result (for example more
    rows than `CC_MAX_ROWS`), the run now records the engine's code for that tool and carries on. Before, the run
    stopped with an internal error and left the evidence of the earlier tools behind with no run record.
  - *What was not done, plainly.* No token was ever asked from a real managed identity, no call to Azure was made,
    and the container image was never run. The image and the deployment code that would run this in Azure are the
    next piece of work, so there is nowhere hosted to switch it on yet. `VALIDATION.md` lists what ran and what did
    not.
  - *One dependency line, no new package.* `pyproject.toml` now names `httpx2` (the HTTP client the MCP library
    already brought into the image, at the version already locked), because the App now imports it itself. The lock
    file and `requirements.lock.txt` gained only that reference; nothing new is installed.
  - *The engine did not change* (`packages/cloud-crawler-core`), so nothing reaches the AddOn and its
    `docs/whats-new-upstream.md` needs no entry.
  - Where to read more: the README ("Connecting to a hosted Azure MCP Server"), `docs/configuration.md`,
    `docs/troubleshooting.md` (the five codes), `docs/known-limitations.md` and `.env.example`.
- **A decision record for running the App hosted, accepted by the owner on 2026-12-18: [ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/).**
  A decision record writes down a choice and why it was made. On 2026-12-18 the owner decided to build the hosted run
  (the App reaching Azure with no person signed in) and a published appliance image next; this record says how, and
  it changes no code, workflow or infrastructure. The owner accepted it as written on 2026-12-18, with Azure MCP
  Server's usage telemetry left on (the setting that turns it off stays). In short: two container apps in one Azure Container Apps environment,
  the appliance and Microsoft's Azure MCP Server 3.0.0 image unchanged and pinned by digest; the appliance calls it over
  HTTP; each app has its own managed identity (an identity Azure gives a running resource, with no password to store),
  and only the Azure MCP one can read Azure, with the built-in Reader role; the image is published as
  `docker.io/hybridcloudworks/img-cc-appliance-app` on a release tag only, signed, and pulled by digest; the deployment
  is Terraform that an agent validates and only the owner applies. The record lists what was checked against the pinned
  server on 2026-12-18 (it does serve HTTP, with the same twelve tools as the contract snapshot) and the three things
  that could not be checked without Docker or Azure. The operator pane, the persistent ledger and on-behalf-of sign-in
  stay "not yet". The next decision record number is now 0009 (`CLAUDE.md`, `CONTRIBUTING.md`, `docs/adr/README.md`).
- **CI now checks that the built image runs the Python that `versions.env` names.** A new step in the `image` job
  of `ci.yml` asks the freshly built appliance image for `python --version` and fails, naming both versions, when the
  answer is not `PYTHON_VERSION` from `infrastructure/docker/versions.env`. The `lint` job already proved that every
  `FROM` line carries the pinned digest, but a digest (a checksum of the base image) says nothing in itself about which
  Python is inside, so a digest moved without its version, or the other way round, could pass unnoticed. The Cloud
  Crawler AddOn has had the same step; `tests/security/test_ci_image_python_version.py` keeps the step in the job,
  after the build, and runs its script against a stand-in for `docker`.
- **The next release carries its build provenance as a file, `cloud_crawler_core-<version>.intoto.jsonl`** (the
  owner's decision of 2026-11-23, "apps: files"; the design is the website's proposed decision record 0044,
  "Signed releases"). Build provenance is a signed record of which workflow, tag and commit built a file. Every release
  already had it, but only in GitHub's attestation store.
  [OpenSSF Scorecard's Signed-Releases check](https://github.com/ossf/scorecard/blob/main/docs/checks.md#signed-releases)
  (a public score for how a project protects its releases) reads only the names of the files attached to the five
  newest releases and counts one ending `.intoto.jsonl` as provenance, so `v0.1.0` and `v0.1.1` score 0. From the next
  release the same proof is attached beside the wheel, and anyone can check a download against it without asking
  GitHub's store: `gh attestation verify <wheel> --repo saulpatinojr/HCW-CloudCrawler_App --bundle <file>.intoto.jsonl`
  (the README, "Releasing the engine", has the full line). What changed:
  - `publish-core.yml`, `attest` job: the provenance step has an id, and its `bundle-path` output (read from the
    action's `action.yml` and `src/main.ts` at the pinned commit: one Sigstore bundle, written as one line, that names
    both the wheel and the sdist) is written to the file by `scripts/release-publish.py write-provenance`. The file is
    JSON lines: one bundle per line, each holding the signed statement, the signing certificate and the public log
    entry. The job then verifies both files against it and keeps it as the workflow artifact
    `cloud-crawler-core-provenance`, because this job cannot write to the repository. The job's permissions are
    unchanged (`contents: read`, `id-token: write`, `attestations: write`).
  - `publish-core.yml`, `release` job: downloads that artifact, verifies the wheel and the sdist against the file
    again with the same strict flags (this workflow file, this tag, this commit), and attaches it. Its permissions are
    unchanged (`contents: write`, `attestations: read`). `build` and `pypi` are untouched.
  - `scripts/release-publish.py`: a release now holds exactly **four** files. Every earlier guard is kept (a draft
    first, the exact list of names, the upload state and sha256 of each file, an existing release never touched, no
    file ever replaced). New refusals, each before anything is created: no provenance file, a file under another name
    or for another version, a second file beside it, a file that is not a provenance statement (for example the SBOM
    attestation), and a file that does not name the wheel and the sdist by their sha256.
  - Keyless: no stored key and no new secret. The signing certificate comes from the job's short-lived sign-in token.
  - A dry run with "attest" ticked now also writes and verifies the file, so the one part it cannot rehearse is the
    attaching itself. Nothing was published and no workflow was started for this change; the first release proves it.
  - AddOn note (for `HCW-CloudCrawler_AddOn`'s `docs/whats-new-upstream.md`, not edited from here): from the first
    release after `v0.1.1` the release carries a fourth asset, `cloud_crawler_core-<version>.intoto.jsonl`. The
    wheel's name, address and contents do not change, and `core-update.yml` reads only the release's tag and fetches
    the wheel by its exact address, so nothing in the AddOn has to change.

- **Decision record 0007: this repository and the `cloud-crawler-core` engine are MIT-licensed** (the owner's
  decision of 2026-11-14). A decision record writes down a choice and why it was made. The licence was already MIT
  (`LICENSE`, both `pyproject.toml` files and `NOTICE` say so), but unlike the sibling repositories no record said it.
  The record lists each App's licence and where it is recorded: CloudAssessor and MigrateOrchestrator are MIT,
  NetworkEyes is Apache License 2.0 by its own decision. Nothing in the code, the wheel or the images changes.
- **A `NOTICE` file at the root of the repository** (the owner's request of 2026-11-14). A NOTICE is the short
  plain-text file that sits beside `LICENSE` and says what the licence covers and where outside material comes from; the
  sibling repositories already have one. It says: the repository is MIT (see `LICENSE`); the engine,
  `packages/cloud-crawler-core`, is written here, released as a wheel on each `vMAJOR.MINOR.PATCH` tag and installed unchanged by
  HCW-CloudCrawler_AddOn; Azure MCP Server 3.0.0 (`@azure/mcp@3.0.0`, MIT according to its npm metadata) is started
  at run time through `npx` and is neither copied into this repository nor built into the appliance image, while the
  contract snapshot `tests/contract/snapshots/azmcp-3.0.0-tools.json` is the server's own tool list (Microsoft's text,
  used under the MIT License of microsoft/mcp) and the hand-written samples in `samples/azure-mcp` follow its result
  shape with fictional values; the samples are fictional; Microsoft, Azure and Entra are Microsoft's trademarks and the
  project is not affiliated with Microsoft; and the bundles are not an audit. The README's licence line now links it.
  Nothing in the engine wheel changes (the file is at the repository root, not in the engine package), so the AddOn's
  `docs/whats-new-upstream.md` needs no entry.

- **CI now checks the workflow files and the Dockerfile with the same three linters as the lab edition, and checks that
  every workflow installs the same uv**
  ([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707), following
  [HCW-HybridCloudWorks issue #1575](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1575)). A linter is a
  tool that reads a file and reports mistakes without running it. The `lint` job in `ci.yml` (already a required check;
  no job is added or renamed, and no workflow file is added, so the workflow set in `tests/unit/test_workflows.py` is
  unchanged) gains these steps, copied from the lab edition's `ci.yml` with the same versions and digests:
  **actionlint 1.7.12** (workflow mistakes, with shellcheck on their scripts), **zizmor 1.31.1** (workflow security,
  on the workflows and on the composite action in `.github/actions`, which is handed the App key) and
  **hadolint 2.14.0** (`infrastructure/docker/Dockerfile`). Each is downloaded at its pinned version and its
  SHA-256 (a fingerprint of the file) is checked before it runs; the three values were checked again against the
  publishers' own checksum files and PyPI on 2026-11-14. `.github/actionlint.yaml`, the same file as the lab edition's,
  tells actionlint that `ubuntu-26.04` is a GitHub-hosted runner. zizmor reported one low finding, which was already
  there: `rehearse-self-merging-pr.yml` runs this repository's own action with `uses: ./...`, where GitHub now offers a
  safer `uses: $/...` form
  ([GitHub's announcement](https://github.blog/changelog/2026-07-30-reference-same-repository-actions-with-self-repository-syntax/),
  [zizmor's explanation](https://docs.zizmor.sh/audits/#self-repository)). The pinned actionlint does not understand
  `$/` and fails on it, so that one line is ignored in the new `.github/zizmor.yml`, with the reason written there
  (only a `printf` runs between the checkout and that line) and the step to undo it once actionlint accepts `$/`.
  zizmor matches the ignore against the whole step, so moving the step down by a line can keep it ignored; the file
  says to check the line number whenever the workflow changes. zizmor still fails the step on every other finding of
  any severity, as in the lab edition. A new step, **Every workflow uses the uv this workflow uses**, runs a new script,
  `scripts/check_uv_pins.py`. It uses only Python's standard library, because it runs before uv is installed, and it
  is the same file in HCW-CloudAssessor_App. `UV_VERSION` in `ci.yml` is the one uv version. The step names the
  workflows that must install it (`pages.yml`, `publish-core.yml`, `security.yml` and `dependabot-lockfiles.yml`); the
  script fails if one of them is missing or does not install that uv. An install counts only as an argument of a `pip`,
  `pipx`, `uv pip` or `uv tool` install command in a `run:` script, outside a comment, so `echo "uv==…"` or a
  commented-out line does not count; and `uv==${UV_VERSION}` counts only in a file that sets `UV_VERSION` outside a
  comment (a YAML key or a shell assignment). It then reads every `.yml` and `.yaml` file under
  `.github/workflows` and every `action.yml` and `action.yaml` under `.github/actions`, at any depth, line by line (so
  the second install in `publish-core.yml` is checked too), and fails on: uv pinned to anything but `==` and that
  exact version (any operator, including `===`, `~=`, `!=`, `>=` and `uv@…`; any spacing; any extras; and the name in
  any case or spelling pip reads as uv, such as `UV` or `Uv[foo.bar]`); pip, pipx, `uv pip` or `uv tool` installing
  uv with no version; `uses: astral-sh/setup-uv`, or the `ghcr.io/astral-sh/uv` image at another tag; `UV_VERSION`
  given another value in any YAML or shell form; and `${UV_VERSION}`, `$UV_VERSION` or `env.UV_VERSION` in a file that
  never sets it. These are reported wherever they are written, comments included. Other packages are left alone (`pyuv`, `uvicorn`, `uv-dynamic-versioning`), and so is `uv_==…`,
  which pip refuses as a name. What it cannot see: a version worked out while a job runs, or an install written in a
  way these patterns do not describe. `tests/unit/test_check_uv_pins.py` (also the same file in both repositories)
  builds a small made-up repository for each of 50 changes that must fail and 21 that must pass, and runs the script
  on this repository with the file list `ci.yml` gives it. `setup-python` in the `lint` job now also runs after an
  earlier failure, because the zizmor install makes a Python environment with `python3 -m venv` (zizmor comes from
  PyPI) and runs then too. Nothing here reaches the
  lab edition: it already runs these steps, and no engine, tool schema or release asset changed, so its
  `docs/whats-new-upstream.md` needs no entry. What ran is in `VALIDATION.md`. The three linters and then the uv check
  run first in the `lint` job, straight after setting up Python and before uv is installed (from Copilot's review of
  the MigrateOrchestrator_App change): before, they ran after `uv sync` and the repository's own scripts, so code in a
  pull request could have rewritten `.github` on disk before it was read.

- `tests/unit/test_workflow_runtime_setup.py` fails when a workflow or composite-action step runs `node`, `npm`, `npx`,
  `python`, `pip` or `uv` on the runner before its job has run `actions/setup-node` or `actions/setup-python`, so the
  runner image's own, older Node.js or Python cannot come back unnoticed
  ([HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)); a deliberate
  exception needs an entry with a reason in its allow-list, which is empty today. A step that starts a runtime through
  a program it runs (the `contract` job's test starts `npx`) is listed in `INDIRECT_RUNTIME` and checked the same way.
  A set-up step with its own `if:` covers only later steps under the same condition (or one of its top-level `||`
  terms), a command in backticks counts like one in `$(...)`, and every set-up step must ask for Python 3.15 or
  Node.js 26 or newer. A step's condition now counts GitHub's unwritten `success()`, a quoted `NAME="a b"` prefix
  counts, setup-uv sets Python up only with a `python-version`, an exact version must meet the full floor (Node.js
  26.11.0), and the two lockfile steps that run uv through a script are listed in `INDIRECT_RUNTIME`.
  A path in front of the interpreter (`/usr/bin/python3`) now counts, as do `python3.15.2`, a wrapper's options
  (`sudo -u nobody`) and a command after a `case` pattern, while a heredoc, a comment or a script quoted across lines
  for a container does not; `&&` and `||` of status functions are followed; and a version with trailing text
  (`26.11.0-rc.1`, `26.11.0.0`) is reported as unreadable.
- `.qlty/qlty.toml` pins qlty's ruff to 0.17.4, the version in `uv.lock`: qlty's own default, 0.14.6, cannot read
  `target-version = "py315"`, so `qlty check` errored on the whole pull request.
- `scripts/check-versions.sh` checks that the base image pin in `infrastructure/docker/versions.env` and every `FROM`
  line of `infrastructure/docker/Dockerfile` agree: each `FROM` must be `PYTHON_IMAGE@PYTHON_IMAGE_DIGEST` (or an
  earlier stage of the same file), the digest must be `sha256:` and 64 hex characters, and the tag must carry
  `PYTHON_VERSION`. It is ported from the Cloud Assessor App's script of the same name and runs in the `lint` job of
  `ci.yml` and in `make lint`. Until now nothing compared the two files, so a digest changed in one place and not the
  other would only have been caught by eye. `tests/unit/test_check_versions.py` runs it against the real files and
  against altered copies (a different digest, a different tag, a version the tag does not carry, a value that is not a
  digest, no `FROM` at all), each of which must fail. The sentences in `versions.env` and `infrastructure/README.md`
  that said nothing in CI compares the two now name the check, and `docs/testing.md`, `docs/troubleshooting.md` and
  `CONTRIBUTING.md` list it.

### Changed

- **The image's base moves to `python:3.15.3-slim-trixie`, the same index digest as the website and the add-ons**
  (2026-12-16). The HCW Python floor rose to 3.15.3 (saulpatinojr/HCW-HybridCloudWorks#2168), and the website's lab
  image and the Cloud Crawler AddOn already run `python:3.15.3-slim-trixie@sha256:b70a7fb3…43e41d`; this repository
  was still on 3.15.2. Both `FROM` lines of `infrastructure/docker/Dockerfile` and `infrastructure/docker/versions.env`
  move together, and `scripts/check-versions.sh` holds them to each other. `requires-python` stays `>=3.15.2,<3.16`:
  the newest uv cannot install 3.15.3 yet. No code change.

- **The "Protect main" ruleset asks for no approving review, and `repository-admin.yml` now writes it that way**
  (owner decision 2026-12-16). Pull requests here are opened under the owner's account, and GitHub never lets the
  author of a pull request approve it, so the rule's one approving review, code owner review and approval of the most
  recent push could only be met with the administrator override. The owner set the live ruleset to 0 approvals with
  both switches off on 2026-12-16, which matches the website and the other HCW repositories; this is the step the
  earlier entry below left to the owner. The `protect-main` task still wrote the old values, and its safety guard only
  stops a run that would *weaken* the live ruleset, so its next run would have raised it back to 1 without a word. It
  now writes 0, `false` and `false`. Conversation resolution, dismissing stale reviews, the extra approval for
  unattributed changes, the required checks, and the deletion and force-push rules are unchanged.
  `tests/unit/test_repository_admin_required_checks.py` follows: the expected payload has the new values, the three
  "weaken this setting" cases for those settings are gone because they are already at their lowest, and the "only
  strengthens" and "live is stricter" cases use settings that can still move. No run is needed: the live ruleset
  already has these values.
- **The workflow runtime check is brought up to round five, the last planned round: a step whose `shell:` is written but
  empty now uses the job's or the workflow's default shell**
  ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
  `tests/unit/test_workflow_runtime_setup.py` (the test that fails a workflow step which runs Node.js or Python before
  its job has set up the version HCW requires) now matches round five of the check, taken unchanged from the canonical
  Python copy in HCW-NetworkEyes_App
  ([HCW-NetworkEyes_App#405](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/405)), which works the same way as
  the website's own check ([HCW-HybridCloudWorks#1726](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1726));
  only this repository's lists are its own, and they do not change. What it means in plain terms:
  - **An empty `shell:` on a step now counts as no shell of its own.** A step can carry a `shell:` line with nothing
    useful in it: `shell:` alone, `~`, `null` (or `Null`, `NULL`), only a comment, `''` or `""`. GitHub's runner then
    uses the job's `defaults.run.shell`, else the workflow's, exactly as if the line were not there (actions/runner,
    `ScriptHandler.cs`). The check read such a step as using the runner's plain default shell instead, so a default such
    as `sudo python3 {0}` (which runs the step with the runner's own Python, through sudo) went unreported. It is now
    reported, and pipx is read under that default too.
  - **A job whose own `defaults.run.shell` is null now uses the workflow's.** `shell:` with no value, `~`, `null` or
    only a comment under a job's `defaults: run:` is YAML's "no value", so the workflow-level default applies, as the
    website's copy reads it; this copy's line reader used to read it as the job's own empty shell. A quoted empty value
    (`''` or `""`) is real text, so it still counts as the job's own empty shell (the runner's default). The reader also
    reads a value that is only a comment as no value.
  - **When the check changes from now on.** The owner decided on 2026-11-14 that round five is the last planned round.
    After it, this check changes only when (1) a real HCW workflow trips it or would get past it, or (2) a reviewer
    shows a way past it that a workflow could plausibly be written with. Any other edge case a reviewer raises is added
    to the known-limits list in the test file's header, not to a new round.

  None of these forms is used in this repository's workflows, so the check finds nothing new here and no workflow
  changes. The test file grows from 1129 to 1134 cases (five new tests, in the same order as the canonical copy's). Test
  only: no engine, catalog or release change, so nothing reaches the lab edition through a wheel; the lab edition
  (HCW-CloudCrawler_AddOn) keeps its own copy of this test and gets the same change in its own pull request, with its
  `docs/whats-new-upstream.md` entry there.
- **Python 3.15.2 is now the minimum.** The owner decided on 2026-11-14 that every Hybrid Cloud Works Python
  repository requires the latest stable release of Python 3.15, which is 3.15.2 (released 2026-10-25). What moved:
  - `requires-python` in both `pyproject.toml` files (the App and the engine `cloud-crawler-core`), from
    `>=3.15.1,<3.16` to `>=3.15.2,<3.16`.
  - `uv.lock` re-locked with `make lock` and uv 0.13.8, the version the workflows install. Only the lock's own Python
    range changed: no package version moved, and `requirements.lock.txt` came out exactly as it was.
  - `README.md`, `CONTRIBUTING.md` and `docs/quick-start.md` now say 3.15.2, and that letting uv download it needs
    uv 0.13.6 or newer (0.13.5 offers only up to 3.15.1).
  - `make setup` now runs `uv python pin --no-project 3.15`. `.python-version` still names the line only, `3.15`, but
    uv refuses to pin that line against the new range (the line also covers 3.15.0 and 3.15.1), so `make setup`
    stopped with "The requested Python version `3.15` is incompatible". `--no-project` skips only that check;
    `uv sync` still picks an interpreter inside `>=3.15.2,<3.16`.
  - **The AddOn.** The engine wheel's `Requires-Python` becomes `>=3.15.2,<3.16` from the next release (the published
    v0.1.1 wheel is unchanged). The AddOn moves its own floor to 3.15.2 in a matching change (already merged there as
    [HCW-CloudCrawler_AddOn#80](https://github.com/saulpatinojr/HCW-CloudCrawler_AddOn/pull/80)) and already runs
    3.15.2, so `core-update.yml` adopts that release as usual. The image already ran `python:3.15.2-slim-trixie`, so
    it does not change.
- **The workflow runtime check is brought up to round four, and now holds Python to 3.15.2**
  ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
  `tests/unit/test_workflow_runtime_setup.py` (the test that fails a workflow step which runs Node.js or Python before
  its job has set up the version HCW requires) now matches round four of the check, taken unchanged from the canonical
  Python copy in HCW-NetworkEyes_App
  ([HCW-NetworkEyes_App#403](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/403)), which works the same way
  as the website's own check
  ([HCW-HybridCloudWorks#1725](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1725)); only this
  repository's lists are its own, and they do not change. The lab edition already runs the same round. What it means
  in plain terms:
  - **The floor moves to 3.15.2.** `PYTHON_FLOOR` (the lowest Python a set-up step may ask for) goes from 3.15.0 to
    3.15.2, the same minimum the first entry above gives the packages. Before, the test still accepted a set-up step
    that asked for 3.15.0 (Copilot's review of this pull request pointed this out). Now a set-up step that asks for
    3.15.0 or 3.15.1, or a command named `python3.15.1`, is below the floor; a line-only `3.15` still means the newest
    3.15 release and passes.
  - **`coproc` is read.** `coproc` is bash's way to start a command in the background (`coproc node x.js`); the
    command it starts now counts like any other.
  - **A step's `shell:` is read the way the runner passes it on**, which is without a shell. So in
    `shell: sudo env PATH="$PATH:/usr/bin" bash -e {0}`, env is handed the literal text `$PATH:/usr/bin` and the
    step's `python3` is quietly the runner's own; that is now reported.
  - **A `shell:` holding a GitHub expression** (a `${{ … }}` value GitHub fills in before the step runs) is read once
    for each value of the job's matrix when it is a plain `${{ matrix.X }}`; any other expression cannot be read, so
    the step is reported for both Node.js and Python.

  None of these forms is used in this repository's workflows, so the check finds nothing new here and no workflow
  changes. The test file grows from 1049 to 1129 cases. Test only: nothing reaches the lab edition, which already
  has round four, so its `docs/whats-new-upstream.md` needs no entry.
- **The workflow runtime check is refreshed to round three**
  ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
  `tests/unit/test_workflow_runtime_setup.py` is the test that fails when a workflow step runs Node.js or Python before
  its job has set up the version HCW requires (Node.js 26.11.0, Python 3.15.0 when this round was written), so the
  runner's own older versions cannot slip back in unnoticed. The Python floor HCW requires has since moved to 3.15.2
  (the first entry above), and the check moves with it in this same change, through round four (the entry above).
  Round three closes the gaps a third review of the check found. Its logic and test
  cases are taken unchanged from the canonical Python copy in HCW-NetworkEyes_App
  ([HCW-NetworkEyes_App#399](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/399)), which gives the same
  answers as the website's JavaScript copy
  ([HCW-HybridCloudWorks#1722](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1722)); only the lists of this
  repository's own steps are its own, and long lines are rewrapped to this repository's 120 columns (each made-up test
  workflow, one long line in the canonical copy, is split into pieces that Python joins back into the same text). What
  it now catches: a command written in quotes (`'node' x.js`) or with a backslash in it, or run through `eval` or
  `builtin`; a command run with `sudo`, which looks programs up in its own fixed list of folders and so gets the
  runner's own version (`sudo env "PATH=$PATH" ...` hands it the job's list instead); a step whose `shell:` is `python`
  or `node {0}`, or that takes it from `defaults.run.shell`. For pipx (a tool that installs and runs Python programs)
  the setting that chooses its Python is followed through `unset`, `export -n` and `declare +x` (which remove a setting,
  or keep it from the programs a script starts), the last change in a shell winning; a bare `python3` no longer counts
  as the set-up Python (only `python3.15` does), and neither does a value over two lines, a path under `/usr/local/bin`,
  one that climbs out of setup-python's folder with `..`, or a pattern the shell would still expand (`python*`,
  `~/...`); and `${{ env.X }}` is worked out one level at a time, as GitHub does. The test's small YAML reader (it reads
  the workflow files without a YAML library) now reads quoted values, comments and block values the way YAML does, reads
  `3.10` as `3.1` as GitHub hands it to an action, and stops with an error on a form it cannot read (an anchor, alias or
  tag, or a matrix item continued on the next line) instead of guessing. Nothing new is found here and no workflow
  changed. The new steps of the `lint` job still pass, because its `setup-python` step runs whenever they do
  (`if: ${{ !cancelled() }}`); with that `if:` taken out of a scratch copy of `ci.yml`, the check names the linter
  install step (it makes zizmor's environment with `python3 -m venv`) and the uv pin check
  (`python scripts/check_uv_pins.py`). The `INDIRECT_RUNTIME` entries (steps that start uv or, in the contract test,
  Azure MCP Server, through a script, which the check cannot see in their own `run:` text) all stay, because the check
  still does not read the runtime in those steps; the note above them now also names `scripts/check_uv_pins.py`, added
  to the `lint` job after the note was written, which is run with `python` (read by the check) and starts nothing.
  Checked here with uv 0.13.8 (details in `VALIDATION.md`): `uv sync --all-packages`, ruff,
  `bash scripts/check-lockfiles.sh` and `uv run pytest -q --cov=packages --cov=src` (2475 passed, 1 deselected; 98
  percent coverage, 901 of the tests in this file, 699 before, at this pull request's first push; after the fixes below,
  2623 passed and 1049 in that file). The Python syntax tree (the code's structure as Python reads it) of this file
  matches the
  canonical copy at `9b96396` once the docstrings and this repository's lists are set aside, and the 12,975 round-three
  cases, the reviewer's 348 and the 66,583 earlier ones give 0 disagreements with the canonical copy. The AddOn
  (HCW-CloudCrawler_AddOn) gets the same change in its own pull request, with its own `docs/whats-new-upstream.md`
  entry; nothing it adopts from this repository (the engine wheel) changes, so this change adds no entry there.
  Copilot's review of this pull request and of its sister pull requests then found six more ways past the check, and a
  review of those fixes one more, all closed first in the two canonical copies (the website's JavaScript and
  HCW-NetworkEyes_App's Python) and copied here unchanged: a `sudo` inside a script that `sudo` already runs (there
  `$PATH` is already sudo's own list of folders, so `sudo bash -c 'sudo env PATH=$PATH node x'` still gets the
  runner's Node.js); a PATH replaced or removed for one command (`env PATH=/usr/bin python3 x`, `env -u PATH node x`,
  `command -p python3 x`, which fall back to the system's default folders); the runner's interpreter named by its
  folder or by an older version (`/usr/bin/python3`, `/usr/local/bin/node`, `python3.14`); one-line `case` clauses
  (`case "$k" in a) node x ;; esac`); a `${{ matrix.* }}` in the workflow-level `env:`, which GitHub does not fill in
  there; pipx under a step's `shell:` that clears or changes `PIPX_DEFAULT_PYTHON` (`shell: env -u PIPX_DEFAULT_PYTHON
  bash -e {0}`); and free-threaded Python names (`python3.14t`), which were not read as Python at all and now are,
  against the same floor. Copilot's second round on these pull requests found six more, closed first in both canonical
  copies the same way: a bare `python3t`, which is whatever free-threaded Python PATH finds; `env -i`
  (`--ignore-environment`, `env -`), which clears PATH so the runner's own runtime is found; the last `PATH=` given to
  env wins, so `env -i PATH=$PATH node x` keeps the set-up one; a step listed in `INDIRECT_RUNTIME` whose `shell:`
  runs through sudo or replaces PATH; pipx given a bare name other than `python3.15` itself (`--python python3.15t`);
  and a `defaults:` written as a one-line mapping, nested ones included (`defaults: {run: {shell: "python {0}"}}`),
  which the workflow reader now reads whole, stopping only on one YAML refuses (a plain value holding a brace, or
  braces and quotes that do not balance or do not match). None of these forms is used in this repository's workflows,
  so the check reports exactly what it did before, and the test file grows to 1049 cases. Details in `VALIDATION.md`.
- **The workflows read the uv version as a shell variable** ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). In the three `uv` install steps of `ci.yml` and the one in `dependabot-lockfiles.yml`, `python -m pip install "uv==${{ env.UV_VERSION }}"` becomes `python -m pip install "uv==${UV_VERSION}"`. `UV_VERSION` is set once in the workflow's own `env:` block, so the version installed is the same; the difference is that GitHub no longer pastes the value into the script text before the shell runs it (a `${{ }}` expression is filled in first, which zizmor, the workflow security checker, reports as a possible template injection at its strictest setting). The other steps of the same file already wrote it this way. No job name changes.
- **opentelemetry-api 1.45.2 fixes CVE-2026-126360.** The `pip-audit` check (it looks up every locked Python package in the public list of known security problems) failed on 2026-11-13 because the lock still held `opentelemetry-api` 1.45.1, for which CVE-2026-126360 was published with 1.45.2 as the fix. `uv lock --upgrade-package opentelemetry-api` moves only that package; nothing else in the lock changes, apart from the lock format number uv 0.13.7 writes (3 to 5), and `requirements.lock.txt` is exported again from it. Found during the workflow runtime-check work ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)), not tracked by an issue of its own.
- The workflow runtime check is refreshed to round two
  ([HCW-HybridCloudWorks#1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)).
  `tests/unit/test_workflow_runtime_setup.py` is the test that fails when a workflow step runs Node.js or Python before
  its job has chosen the version, so the runner's own older versions cannot slip back in unnoticed. Its logic and test
  cases are taken unchanged from the canonical Python copy in HCW-NetworkEyes_App
  ([HCW-NetworkEyes_App#395](https://github.com/saulpatinojr/HCW-NetworkEyes_App/pull/395)), which works the same way as
  the website's own check ([HCW-HybridCloudWorks#1719](https://github.com/saulpatinojr/HCW-HybridCloudWorks/pull/1719));
  only the lists of this repository's own steps are its own. It now reads a script the way the shell runs it in more
  places: the script a shell is fed through a heredoc (`bash <<'EOF'`, a block of text handed to a command), the
  commands a heredoc's text runs with `$(...)`, and `$'...'` strings, while the rest of a heredoc's text and a `$` the
  shell passes on as text stay plain text. A step that runs `pipx` must hand pipx the Python a set-up step installed:
  the runner's own (`/usr/bin/python3`, or the Azure CLI's `/opt/az/bin/python3`) and a value the test cannot work out
  (`"$(command -v python3)"`) no longer count, `${{ steps.<id>.outputs.python-path }}` counts only from an earlier
  `actions/setup-python` step that is sure to have run, a shell variable set earlier in the script counts only in the
  same shell, and `sudo` passes the setting on only with `-E` or `--preserve-env`. Composite actions
  (`.github/actions/<name>/action.yml`, a list of steps that workflows reuse) are checked like a job of their own. A
  version file is read only when it is a `.python-version`, `.nvmrc` or `.node-version` file inside the checkout,
  `3.15.x` reads as the 3.15 line, YAML's folded `>` scripts and empty values are read as YAML reads them, and a
  workflow written in a shape the reader cannot follow (a step list on one line) now fails the test instead of being
  skipped. This copy's own check of composite actions, kept from before, is dropped, because the shared copy now reads
  them itself: `.github/actions/self-merging-pr/action.yml` is read with the same rules, and an exception for one of its
  steps would be keyed `.github/actions/self-merging-pr/action.yml > composite > step name > runtime` (it was
  `actions/self-merging-pr/action.yml > (composite) > ...`; no exception used the old key). Nothing new was found here:
  the composite action runs only `gh`, and no workflow runs pipx. The three steps that start a runtime through a program
  (the `contract` job's test, which starts `npx`, and the two lockfile steps that run uv through a script) stay in
  `INDIRECT_RUNTIME`, the list of steps that start a runtime the check cannot see: the check still does not read the
  runtime in their own `run:` text. It also carries the fourth review round's fixes (Copilot on
  [HCW-NetworkEyes_AddOn#109](https://github.com/saulpatinojr/HCW-NetworkEyes_AddOn/pull/109),
  [HCW-MigrateOrchestrator_AddOn#75](https://github.com/saulpatinojr/HCW-MigrateOrchestrator_AddOn/pull/75) and
  [HCW-MigrateOrchestrator_App#118](https://github.com/saulpatinojr/HCW-MigrateOrchestrator_App/pull/118)): a comment
  after a block value in `env:` or `with:` (a value written over several lines after `|`) ends the value instead of
  being read into it; a GitHub expression given to pipx chooses its Python only when it is setup-python's `python-path`
  output, `env.pythonLocation`, or an `env.X` or `matrix.X` whose value does, and `$pythonLocation` counts only after a
  set-up step; a runner path written with `.` or `..` (`/usr/bin/../bin/python3`) is still the runner's; and a set-up
  step under `(a || b) && c` now covers a later step under `a && c`. No workflow changed. The AddOn
  (HCW-CloudCrawler_AddOn) gets the same change in its own pull request, with its own `docs/whats-new-upstream.md`
  entry.
- The workflow runtime check, `tests/unit/test_workflow_runtime_setup.py`, is now the finished copy every HCW
  repository runs ([HCW-HybridCloudWorks issue
  #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). It is the test that fails when a workflow
  step runs Node.js or Python before its job has chosen the version, so the runner's own older versions cannot slip
  back in unnoticed. It now carries the same logic and test cases as the original (the website's
  `scripts/workflow-runtime-setup.test.mjs`), taken from the Python copy in `saulpatinojr/HCW-NetworkEyes_App`;
  only the lists of this repository's own steps are its own.
  What the finished copy reads that this one did not: `yarn` and `pnpm` count as Node.js, and `pytest` and `pipx`
  as Python; a step that runs `pipx` must also say which Python pipx uses (`--python`, or `PIPX_DEFAULT_PYTHON` in
  front of it or in an `env:` block), because pipx otherwise builds its tools on the runner's own Python even after
  `actions/setup-python`; the script given to `bash -c` or `sh -c` is read, while the same words handed to a
  container stay the container's; more words that run the next word are followed (`nohup`, `stdbuf`, `timeout`,
  `env -S`, `command -p`, `--`); and a set-up step's own `if:` covers a later step only when that step's condition
  makes it true, never by matching text that a step can change (`env.*`, `steps.*` of a later step).
  Two empty lists join it: `PIPX_ALLOWED` and `BELOW_FLOOR_ALLOWED`, for a deliberate exception with its reason.
  This repository's copy keeps one addition of its own from before: it also checks the steps of each composite
  action under `.github/actions` (the website's and the add-ons' copies read workflows only), now with the same
  reader as the workflows.
  Nothing new was found here: every step already sets its version up first, and no workflow runs pipx. The three
  steps that start a runtime through a program (the `contract` job's test, which starts `npx`, and the two lockfile
  steps that run uv through a script) stay in `INDIRECT_RUNTIME`; every other script a workflow calls was read on
  2026-11-13 and starts nothing the check cannot see. No workflow changed. The AddOn already runs the identical
  check, so its `docs/whats-new-upstream.md` needs no entry.
- **uv 0.13.7 to 0.13.8 in every workflow** ([HCW-HybridCloudWorks issue
  #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). uv is the tool that installs this
  repository's Python packages and keeps `uv.lock` (the file that records the exact versions installed). 0.13.8 is a
  small bug-fix release ([its release notes](https://github.com/astral-sh/uv/blob/0.13.8/CHANGELOG.md)) and does not
  change how the lock file is written. The pin moved in the same places as last time: `ci.yml` and
  `dependabot-lockfiles.yml` (`UV_VERSION`), `security.yml`, `pages.yml` and both install steps of `publish-core.yml`;
  `tests/unit/test_workflows.py` now expects 0.13.8 in the release workflow (the `--no-create-gitignore` build flag it
  guards is still there in 0.13.8), and the uv wording in `README.md` and `CONTRIBUTING.md` follows. No lockfile
  changed. The engine wheel and its source archive built by 0.13.8 are byte-identical to 0.13.7's; the software bill
  of materials (`cloud-crawler-core.cdx.json`) lists the same five packages, and only its tool version line, its
  random serial number and its timestamp differ (the last two differ on every run anyway). `VALIDATION.md` has the
  details.
- **uv 0.11.32 to 0.13.7 in every workflow** ([HCW-HybridCloudWorks issue
  #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). uv is the tool that installs this
  repository's Python packages and keeps `uv.lock` (the file that records the exact versions installed). The old
  version could download only a beta of Python 3.15; 0.13.0 is the first uv that can fetch a finished 3.15 (3.15.0)
  and 0.13.5 the first to offer the 3.15.1 this repository requires, and 0.13.7 is the version
  `saulpatinojr/HCW-NetworkEyes_App` already uses, so the App repositories now share one uv. The pin moved in `ci.yml`
  and `dependabot-lockfiles.yml` (`UV_VERSION`), `security.yml`, `pages.yml` and both install steps of
  `publish-core.yml`; `tests/unit/test_workflows.py` now expects 0.13.7 in the release workflow (the
  `--no-create-gitignore` build flag it guards was checked again in 0.13.7), and the uv wording in `README.md` and
  `CONTRIBUTING.md` follows. `uv lock --check` passes with uv 0.13.7 and a fresh export leaves `uv.lock` and
  `requirements.lock.txt` exactly as they were, so no lockfile changed. No Dockerfile copies uv (the image installs
  from the exported lock file with pip), so the image does not change. One visible difference: the release's software
  bill of materials (`cloud-crawler-core.cdx.json`, the list of what the engine wheel depends on) made by uv 0.13.7
  lists the same five packages but also gives each one's download addresses and sha256 hashes, so the file grows from
  about 2 KB to about 19 KB. `VALIDATION.md` has the details.
- Python 3.15 and Node.js 26, the HCW runtime floors (the newest Python line and the newest Node.js long-term-support
  line; [HCW-HybridCloudWorks issue #1707](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1707)). Before,
  this repository ran Python 3.14 and its contract test ran on Node.js 22, while the website and the AddOns were
  already on 3.15.2.
  - **The image.** Its base moves from `python:3.14.10-slim-trixie` to `python:3.15.2-slim-trixie` (CPython 3.15.2 on
    Debian 13), pinned by its index digest `sha256:65a65fc7b30b…` in `infrastructure/docker/versions.env` and in both
    `FROM` lines of `infrastructure/docker/Dockerfile`. It is the same pin as the website's lab image and the Cloud
    Crawler AddOn, and on 2026-11-12 Docker Hub showed `python:3.15-slim-trixie` on the same digest and no 3.15.3. The
    Dockerfile's `python3.14` folder names become `python3.15`.
  - **Python everywhere else.** `.python-version` now names the 3.15 line (`3.15`, as the AddOn does) instead of
    3.14.6, `make setup` pins the same, `requires-python` in both `pyproject.toml` files is `>=3.15.1,<3.16` (the
    AddOns' range), ruff checks against `py315`, and every workflow's `setup-python` asks for `3.15`. `uv.lock` and its
    export `requirements.lock.txt` were made again with uv 0.11.32 (the version the workflows install): no package
    version changed; only the Python 3.14 wheels and one 3.14-only marker dropped out. Every locked package has a
    wheel for 3.15, so nothing is compiled from source. uv 0.11.32 cannot download a finished Python 3.15 by itself, so
    `CONTRIBUTING.md` now says to install 3.15 first; in CI, `setup-python` does that.
  - **Node.js.** The `contract` job in `ci.yml` installs Node.js 26 instead of 22. ADR 0001 said Node.js 22 was needed
    for `npx @azure/mcp@3.0.0`, but the package accepts Node.js 22 or later (its npm `engines` field), so the ADR gains
    a dated "Update of 2026-11-12" rather than a rewritten line, and the README, `CONTRIBUTING.md`, the docs and the
    "npx is not on PATH" messages say Node.js 26.
  - **The AddOn.** The engine wheel's `Requires-Python` becomes `>=3.15.1,<3.16` from the next release (the published
    v0.1.1 wheel is unchanged). The AddOn already requires 3.15.1 or later and runs 3.15.2, so it needs no change.
  - Every job that runs Python or Node.js already chooses its version with `setup-python` or `setup-node`; none relies
    on the runner's own interpreter, so no step was added. Checks run: `VALIDATION.md`, "Ran for the move to Python
    3.15 and Node.js 26".
- The appliance image's base moves from `python:3.14.8-slim-trixie` to `python:3.14.10-slim-trixie` (CPython 3.14.10 on
  Debian 13), pinned by its index digest `sha256:af8a5aa14780…` in `infrastructure/docker/versions.env` and in both
  `FROM` lines of `infrastructure/docker/Dockerfile` together. 3.14.10 is the newest Python 3.14 build on Docker Hub
  (read on 2026-11-07; `python:3.14-slim-trixie` points at the same digest and no 3.14.11 exists), and it is the same
  pin as the Cloud Assessor App. The final stage keeps its `apt-get upgrade` step for Debian security fixes published
  after the base. `.python-version` and `make setup` stay on 3.14.6, the local and CI interpreter (the newest 3.14
  build uv 0.11.32 can download) and the floor of `requires-python`; the image's 3.14.10 is inside the same range.
  The image was not built or scanned in this change; `image-scan.yml` scans it on the pull request (`VALIDATION.md`).
- `dependabot-lockfiles.yml` now says why the HCW Main Admin App's token could not be made when that step fails (issue
  #70). Before, the only message named missing secrets, so a 401 from a wrong key was first read as "not set". The new
  step runs only when the token step fails, after the check that both secrets are present, and names the usual causes:
  a private key that is not that App's, a Client ID that is not that App's, or the App not installed on this
  repository. `tests/unit/test_workflows.py` pins it. Repository process only; nothing in the engine, the image or the
  API changes.

- CodeRabbit, the review bot, is removed until further notice (the owner's instruction of 2026-11-06): its settings file
  `.coderabbit.yaml` is deleted and the README no longer lists it among the repository's configuration. Earlier
  `VALIDATION.md` sections, the decision record and the test comments that credit a CodeRabbit finding record what was
  true then and stay. Repository process only; nothing in the engine, the image or the API changes. The `Protect main`
  ruleset still requires one approving review, as `.github/workflows/repository-admin.yml` sets it; lowering it there
  and in the live ruleset is the owner's step.

### Fixed

- **The engine wheel and its source archive now carry the MIT licence text**
  (found in the licensing review of the App repositories, 2026-11-14). A wheel is
  the ready-to-install file that a Python package is shipped as, and the sdist is its source archive; `publish-core.yml`
  attaches both to each release, and the AddOn installs the wheel. Until now their metadata said
  `License-Expression: MIT`, but neither file held the licence itself, which the MIT licence asks to travel with every
  copy. The package folder now keeps a copy of the root `LICENSE`, `packages/cloud-crawler-core/pyproject.toml` lists it
  under `license-files` (the standard way, [PEP 639](https://peps.python.org/pep-0639/)), and the wheel names it in a
  `License-File` line. `scripts/verify-core-wheel.py`, the check the release runs on the wheel, now refuses a wheel
  without it, and the new `tests/unit/test_core_wheel.py` builds both archives the way the release does on every pull
  request and fails if the licence is missing or differs from the root one. The licence and the version are unchanged;
  the AddOn gets the file with the next release it adopts.

### Security

- **Three accepted SQLite findings in the image scan register are renewed for 30 days, to 2027-01-15.** The entries for
  CVE-2026-119373, CVE-2026-119374 and CVE-2026-119379 in `.trivyignore.yaml` (the list of image vulnerabilities the
  owner has chosen to live with, each with a reason and an end date) ran out on 2026-12-13, and from that day
  `tests/unit/test_image_scan.py::test_the_register_is_sound_today` failed the required `test` check on `main` and on
  every pull request. The register's own rule was followed: a fresh image scan (run 49731510689) still finds no fixed
  `libsqlite3-0` in Debian 13, nothing in the appliance or the engine mentions SQLite, and importing all 34 modules on
  Python 3.15.2 still loaded neither Python's `sqlite3` module nor the library. Each entry says so and carries the new
  date. The owner's original acceptance (issue #80) was for 30 days, so the renewal is too.

- The image scan's accepted-risk file (`.trivyignore.yaml`) accepts CVE-2026-119373, CVE-2026-119374 and
  CVE-2026-119379 in `libsqlite3-0` 3.46.1-7+deb13u2 until 2026-12-13 (renewed to 2027-01-15, above), the owner's
  decision on #80. Each needs a program that feeds SQLite crafted full-text-search data, an attacker's database file
  or an attacker's changeset; nothing in the appliance uses SQLite (importing every appliance and engine module, 34,
  loads neither Python's `sqlite3` module nor the C library; checked 2026-11-13). Debian has marked them minor and
  will not fix them in Debian 13. The weekly scan had warned about the three since 2026-11-09.

## [0.1.1] - 2026-11-04

### Security

- **The appliance refuses to start without sign-in on a non-loopback address** (ticket #8, owner decision of 2026-10-26,
  [ADR 0004](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0004-entra-token-validation-on-api-and-mcp/) amendment). With `CC_AUTH_MODE=off` and
  `CC_BIND_HOST` anything but a loopback address, the process now exits 3 and names the way out, unless
  `CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true` is set on purpose (lab only; it is refused with sign-in on, and it still
  writes the one `warning` line). The default is unchanged: sign-in off on `127.0.0.1` starts as before. **Behaviour
  change:** the container image binds `0.0.0.0` and does not set the opt-out, so `docker run` with no settings now exits
  3. Run it with sign-in on (`CC_AUTH_MODE=entra`, `CC_ENTRA_TENANT_ID`, `CC_ENTRA_AUDIENCE`) or, in a lab only, add
  `-e CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true`. The `ci.yml` image job now proves the refusal, the opt-out start and
  the sign-in start.
- **Optional app-role check** (`CC_AUTH_REQUIRED_ROLES`, comma or space separated app role values, empty by default so
  nothing changes). With sign-in on and roles listed, a valid token whose `roles` claim holds none of them gets `403`
  with a generic body that names no role. Person-only tools still need a delegated token with the scope
  `access_as_user`, exactly as before; the role is a separate gate. Refused when sign-in is off.
- **The engine's secret-shape pattern is no longer quadratic on a repeated `eyJ`, and a token glued to the text in front
  of it is redacted** (ticket [#53](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/53)).
  `redact_payload` runs `_SECRET_SHAPED` (`packages/cloud-crawler-core/src/cloud_crawler_core/redaction.py`) over every
  string it ingests, and its JSON web token alternative took time proportional to the square of the text on a long run
  of `eyJ` with no dot: 65,535 characters (`"eyJ" * 21845`) held the process for about a second, and about 80 such
  strings fit in a 5 MB upload. [Pull request 59](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/59) made it
  linear, but its version left a regression. It is on `main` and in no release (the latest tag, `v0.1.0`, does not
  contain it). A token glued directly to a preceding letter, digit, `_` or `-` (`Bearer%20<token>`, `%3D<token>`, an
  escaped `\n<token>`, `x-<token>`) kept its header readable, and a truncated two-part token, a token with an opaque
  payload and an unsigned token (`header.payload.`) were **not redacted at all**. The pattern from before pull request 59
  redacted all of those. This entry replaces the earlier one and fixes the regression.
  The pattern now starts at the start of a run of token characters, skips the part of the run in front of its first
  `eyJ`, and then matches what the old pattern matched from that `eyJ`. The key and header alternatives (`AccountKey=`,
  `SharedAccessKey=`, `sig=`, the private key header) also take a token that follows them in the same run, because their
  values can stop in the middle of a run. **What this is meant to do:** every JSON web token shape the old pattern
  redacted is redacted, glued or not, including behind a key value or a private key header, and the token characters of
  the same run in front of the token are redacted with it (the `20` of `Bearer%20<token>`). **What the tests check:**
  that, on enumerated layouts and on a seeded fuzz of 300,000 texts over the whole pattern, with a copy of the old pattern
  as the yardstick. They are samples, not a proof. **Not covered:** (1) a match stops at the end of the second segment,
  so the signature of a normal three-part token stays readable, as it always did; (2) a key value that runs straight into
  a token swallows the token's first segment, also as before; (3) when two secrets touch with no separator the match
  boundaries can differ from the old pattern. The case seen is a token whose second segment runs into a keyword
  (`<token>.<segment>AccountKey=<value>`), where the key's value stays readable; the old pattern did the same unless a
  `ghp_` match came first. The fuzz shows it in 27 of 300,000 random glued texts, and the tests set a ceiling on that
  count. The page "Known limitations" describes all three.
  Tests: the hostile-set check now covers 42 text families at two sizes (the 30 from before and 12 new ones that chain
  key values and key headers with long runs of `eyJ`), the old quadratic pattern is kept to prove the timing check would
  have caught it (and a key tail that is not optional, to prove the new families are guarded), and a new test file
  compares the pattern with the whole old pattern. These tests fail on the version from pull request 59 and on a fix
  without the key tails. The engine public surface does not change; the fix reaches the AddOn at the next engine release
  (ADR 0002), after which its `MAX_TOKEN_STARTS` guard in `src/cloud_crawler_lab/inputs.py` can be removed.

### Added

- A short sandbox runbook in the README, "Checking sign-in against a real tenant": Azure CLI and PowerShell steps that
  create the Entra app registration with an app role (`CloudCrawler.Access`) and a delegated scope (`access_as_user`,
  deliberately a different value), start the appliance with sign-in on, make seven calls with the expected status codes,
  and clean up. A test fails if the role and the scope values ever match. It has since been run against a real tenant
  (see "Changed" below, and `VALIDATION.md`). The engine package is unchanged, so the AddOn needs no entry in its `docs/whats-new-upstream.md`.
- **The remaining guide pages on the documentation site** (ticket #11): Quick start, Installation, Configuration,
  Deployment, Operations, Testing and Troubleshooting, so the site now has the whole standard page list. Each is a
  numbered procedure for a junior administrator: one action per step, what you should see after it, PowerShell 7 and Git
  Bash commands where they differ, and a link to the official documentation for every outside tool. The commands were run
  before they were written down (`VALIDATION.md` lists which). Deployment and Operations say plainly what is not supported
  yet, and describe the sign-in hardening from the entry above as it now behaves (the start-up refusal, its lab opt-out and
  the optional role check). `pages.yml` now also runs when a file in `docs/*.md` changes; before, a change to a guide page
  alone did not rebuild the site. Documentation and tests only: the engine, the tool schemas and the image are unchanged
  by this entry, so there is nothing for the AddOn's `docs/whats-new-upstream.md`.
- **The engine reads Terraform state and plan evidence** (ticket
  [#54](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/54),
  [ADR 0005](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0005-terraform-evidence-is-read-through-a-provider-type-table/)). The evidence kinds `tf-state`
  (a Terraform state file, version 4) and `tf-plan` (the JSON of `terraform show -json`, format 1.x) were accepted since
  0.1.0 but only stored unread, so every claim about a Terraform resource was `unknown`. They are now normalised into the
  same `NormalizedResource` rows the Resource Graph export gives, through a table of 31 azurerm resource types (and a 32nd,
  the node pool, which joins its cluster) that covers every Azure type a wave-one detector reads (`normalize/terraform.py`, `normalize/terraform_types.py`). Plain words: a
  Terraform state or plan of the sample estate now gives the same verdicts as the Resource Graph export of that estate for
  every claim whose properties Terraform carries: of the 39 judgements in the wave-one acceptance test, 35 are identical
  and the four private endpoint claims, which Terraform keeps in a separate resource, are `unknown` and name the missing
  property. A plan can be judged before anything is built.
  - **Nothing is guessed.** A property the document does not carry, carries as null, or marks sensitive is left out, so
    the detector answers `unknown` and names it. For the three fields that mean "none" when a Resource Graph export omits
    them (`identity`, `tags`, `zones`), a row now lists what its evidence cannot say in the new optional field
    `NormalizedResource.notCarried`, and the `managed-identity`, `tag-required` and `zone-redundancy` readers answer
    `unknown` for them. A Resource Graph export is read exactly as before (`notCarried` is an empty list). A plan
    also says what it does not know: real Terraform leaves a map entry that is only known after apply out of `after` and
    records it in `after_unknown` only, so a map of tags can look complete when it is not. Anything unknown at or under
    `tags` or a zone attribute now makes that field not carried (for `identity`, the block, an element or its type; a new
    resource's `principal_id` and `tenant_id` are always unknown and do not matter), so the tag claims `exists`, `neq` and
    `absent` answer `unknown` instead of a false answer. When a plan has no `resource_changes` and is read from
    `planned_values`, which marks nothing as unknown, tags, identity and zones are always not carried. A claim's tag
    selector and a decision scope's tag selector cannot be applied to a row whose tags are not carried; the claim answers
    `unknown` for it (it used to be not applicable, or silently out of scope). A zone that is a blank string (empty or
    only whitespace), on a virtual machine's `zone` or in a `zones` list, is neither "no zone" nor a zone with a blank
    name: it is not carried, so the zone claims answer `unknown`.
  - **A plan never wins and never closes** (behaviour change in the drift engine and the ledger, for every kind). A
    Terraform plan describes what Terraform would build, not what exists. A plan row no longer replaces a row of the same
    resource from a Resource Graph export, an Azure MCP result or a state, whichever record is later; a verdict that rests
    on plans alone, or one that cites a record the ledger does not hold (a finding that cites nothing keeps the old
    behaviour), no longer closes an open contradiction as `fixed`; a plan still evaluates and can open a contradiction. An observed row that cannot be placed in a decision's tag
    scope (its tags are not carried) is not stood in for by a plan row of the same resource: the answer is `unknown`, unless another observed row of the
    resource is in scope and decides it.
    Before, an export that showed a database not zone redundant followed by a plan that would make it so flipped the
    verdict to supported and closed the contradiction. A finding about a resource now cites the one record its row came
    from (it used to cite every record with a row in scope). A state still behaves as before, and
    `docs/known-limitations.md` says that a state is what Terraform last applied, not what Azure holds.
  - **Secrets stay out.** Values Terraform marks sensitive (`sensitive_attributes`, `after_sensitive`) are withheld before
    any value is read, only the values the table names are copied, and the stored payload is the rows plus a content-free
    summary (`{"resources": [...], "terraform": {...}}`), not the document. **Behaviour change:** `evidence_get` for these
    two kinds used to return the redacted document; it returns the rows. A document that is not a version 4 state or a
    1.x plan used to be stored unread; it is now refused with `invalid_request`. A record that an older engine stored
    that way (possible only in a ledger that outlived an upgrade) is read as holding no rows, where it would otherwise
    have ended a drift evaluation with a validation error.
  - **Bounded.** A document is refused above 100 levels of nesting or 1,000,000 values (checked before hashing and
    redaction, which recurse) with `too_large`, and above `max_rows` rows and folded node pools together with
    `too_many_rows` (a node pool is not a row; before, 160,000 of them with 5,000 clusters took 10 seconds of processor
    time). `CC_MAX_ROWS` counts mapped resource rows and folded node pools together, not every resource in the document
    (`docs/configuration.md` says so). A number that is not finite, an integer of more than 4,300 digits or text with a lone surrogate is refused with
    `invalid_request` instead of a plain error. The normaliser uses no regular expression. The summary also counts the
    instances that carry no sensitivity markers at all (`markersAbsent`), and a saved `terraform show -json` is now
    ignored by `.gitignore` (`*.tfplan.json`, `*.tfstate.json`).
  - **A resource a plan creates** has no Azure id yet: its row is keyed `terraform:<address>`, correlated as a
    `terraform-address`, and takes the subscription the caller declares in the evidence subject.
  - New fictional fixtures (`samples/terraform/`), three goldens and a table snapshot, 369 new tests, and the
    known limits in `docs/known-limitations.md` (private endpoints, data sources, other providers, not yet run against a
    state written by the azurerm provider itself). The tool description of `evidence_ingest` now names the two kinds.
    Engine change: it reaches the AddOn at the next engine release (ADR 0002), where its `docs/whats-new-upstream.md`
    gets its entry; no version is changed here.

### Changed

- **Documents now record the real-tenant sign-in run of 2026-10-26** (ticket #8) instead of saying it "has not been run yet".
  The README runbook "Checking sign-in against a real tenant" was run once in the owner's demo Microsoft Entra tenant
  ([the result](https://github.com/saulpatinojr/HCW-CloudCrawler_App/issues/8#issuecomment-6409098598)): all seven calls
  answered as written, the person check, the start-up refusal and the role gate worked, and a real version 2.0 token
  carried the expected `iss`, `aud`, `scp` and `roles` values. `VALIDATION.md` has a new dated "Ran" entry and a rewritten
  "Did not run" row; the README, ADR 0004 (a dated update, no decision changed) and the Deployment, Operations,
  Configuration, Known limitations, Security and Testing pages say the same. Still not verified: HTTPS ingress behind a
  public host name, a token from an application permission, an unassigned user with "Assignment required?" on, an
  expired or other-tenant token, signing-key rotation, the `api://<app id>` audience form (and the version 1.0 `iss`
  form) and the `idtyp` claim; only the demo tenant was used. Documentation only: the engine, the tool schemas, the
  image and the code are unchanged, so there is nothing for the AddOn's `docs/whats-new-upstream.md`.
- **The engine and the appliance now accept Python 3.15** (website issue
  [saulpatinojr/HCW-HybridCloudWorks#1386](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1386)). Both
  `pyproject.toml` files said `requires-python = ">=3.14.6,<3.15"`, so the published wheel
  `cloud_crawler_core-0.1.0-py3-none-any.whl` carries `Requires-Python: <3.15,>=3.14.6` and pip refuses to install it
  on Python 3.15 (`Package 'cloud-crawler-core' requires a different Python: 3.15.2 not in '<3.15,>=3.14.6'`). The
  AddOn (`saulpatinojr/HCW-CloudCrawler_AddOn`) is moving to the website's Python 3.15.2 base image and installs that
  wheel with `pip install --require-hashes --no-deps`, which cannot override the range. The ceiling is widened, not
  moved: the range is now `>=3.14.6,<3.16` in both files and in `uv.lock`, the lower bound, the pinned 3.14.6
  interpreter (`.python-version`), the CI runners and the appliance image (`python:3.14.8-slim-trixie`) are unchanged,
  and the test suite was run on 3.14 and on 3.15.2 (see the pull request). This reaches the AddOn only through the
  next release: the version is `0.1.1` in all six places so that the tag `v0.1.1` can publish a wheel whose
  `Requires-Python` admits 3.15 (the `v0.1.0` wheel cannot be changed).
- Dependencies: `pydantic` 2.14.1 → 2.14.2 (the exact pin in `pyproject.toml`) with `pydantic-core` 2.50.1 → 2.50.2, and
  `sse-starlette` 3.5.0 → 3.6.0 (through the `mcp` SDK), in `uv.lock` and `requirements.lock.txt`. This replaces the
  open Dependabot pull requests #62 and #65, which both failed `lint`: #62 rewrote the export in a shape `uv export`
  does not produce, and #65 moved `sse-starlette` in the export alone and left `uv.lock` at 3.5.0. The engine package's
  `pydantic>=2.14,<3` range is unchanged, so nothing reaches the lab edition.
- **Dependabot Python pull requests no longer need a hand-run `make lock`**
  ([ADR 0006](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0006-dependabot-pull-requests-regenerate-the-lockfile-export/)). `.github/dependabot.yml`
  excludes `requirements.lock.txt` from the `uv` entry (`exclude-paths`), so Dependabot edits `pyproject.toml` and
  `uv.lock` only. The new `.github/workflows/dependabot-lockfiles.yml` regenerates the export on Dependabot's own pull
  requests and pushes it with a short-lived, contents-only token of the HCW Main Admin GitHub App (the one the add-ons'
  `core-update.yml` uses; ADR 0006 was amended on 2026-11-04 to reuse it instead of a new App), so the required checks run
  on that commit as on any push (a push made with `GITHUB_TOKEN` would start none, and checks from a
  `workflow_dispatch` run never count as a pull request's required checks). **Owner step:** install HCW Main Admin on this
  repository and add the Dependabot secrets `HCW_MAIN_ADMIN_CLIENT_ID` and `HCW_MAIN_ADMIN_PRIVATE_KEY` (ADR 0006,
  Validation; issue #70); until then the
  workflow stops with an error naming them. `scripts/export-lockfiles.sh` is now the one place the export flags live:
  `make lock` and `scripts/check-lockfiles.sh` call it too. `tests/unit/test_workflows.py` pins what the workflow may do.

## [0.1.0] - 2026-10-25

The first release of the engine `cloud-crawler-core` 0.1.0 and the App edition 0.1.0, first merged in
[saulpatinojr/HCW-CloudCrawler_App#2](https://github.com/saulpatinojr/HCW-CloudCrawler_App/pull/2). The release
carries the engine wheel the AddOn adopts (ADR 0002), the sdist and a CycloneDX SBOM, and provenance and SBOM
attestations for the wheel and the sdist.

In short: the engine (`cloud_crawler_core-0.1.0-py3-none-any.whl`, which depends on pydantic only); the appliance with its
MCP server and `/api/health`; optional Microsoft Entra sign-in (off by default, so use it on a trusted lab network only until
it is turned on, ADR 0004); a pipeline that checks the tag against every package version before it builds anything. Check
where a file came from with `gh attestation verify <file> --repo saulpatinojr/HCW-CloudCrawler_App`.

### Security

- Microsoft Entra sign-in for `/api` and `/mcp` (ticket #8, [ADR 0004](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0004-entra-token-validation-on-api-and-mcp/)). With `CC_AUTH_MODE=entra` every route except `GET /api/health` needs a valid Entra access token: RS256 signature against the tenant's signing keys (JWKS, fetched over HTTPS with a timeout and a short cache), `iss` (v2.0 and v1.0 forms), `aud`, `exp` and `nbf` with a declared clock skew, and `tid`. A failure is `401` with `WWW-Authenticate: Bearer` and the usual error shape; unreachable signing keys are `503`. The token and its claims are never logged. The human-only tools (`adr_accept`, `review_decide`, `collection_run_azure`) take the actor from the token's `oid`, need a person's delegated token (scope `access_as_user`, not an app-only token), and refuse a typed `actorId` that differs; `adr_create` records the token as author. New settings: `CC_AUTH_MODE`, `CC_ENTRA_TENANT_ID`, `CC_ENTRA_AUDIENCE`, `CC_ENTRA_HUMAN_SCOPE`, `CC_ENTRA_CLOCK_SKEW_SECONDS`, `CC_ENTRA_JWKS_CACHE_SECONDS`, `CC_BIND_HOST` (all in `.env.example`). The default is still `off`: a lab-only warning stays in the README. Entra settings with sign-in off, or `entra` without a tenant or audience, stop the start-up. Not tested against a real tenant (`VALIDATION.md`). The engine package is unchanged; the tool schemas make `actorId` optional, which the AddOn's `docs/whats-new-upstream.md` should record.
- The server binds `127.0.0.1` unless `CC_BIND_HOST` is set; the container image sets `CC_BIND_HOST=0.0.0.0`, so the image listens as before. `/api/health` reports `auth`.

### Added

- **First implementation slice of Cloud Crawler, App edition** (website
  proposal *Azure Architecture MCP Appliance on Azure MCP Server 3.0*,
  section 28).
  - `packages/cloud-crawler-core` 0.1.0: the evidence, provenance,
    collection-run, decision, alternative, claim, cost-estimate, drift-finding,
    contradiction, review-proposal and approval models; canonical hashing;
    payload redaction and the content-free log guard; the Azure Resource Graph
    export normaliser; the detector registry with `zone-redundancy` (SQL
    databases, storage accounts, App Service plans, PostgreSQL flexible
    servers, Cosmos DB accounts, AKS clusters, virtual machine scale sets and
    public IP addresses; a single virtual machine row answers `unknown`
    because redundancy is a property of the instance set); the drift engine
    (severity-weighted score, coverage, one proposal per contradicted claim);
    the in-memory ledger; the report bundle with `NOT-AN-AUDIT.md`.
  - The remaining wave-one detectors (proposal section 22): the boolean
    `public-access-disabled` (`publicNetworkAccess`, the PostgreSQL `network`
    block and the AKS private API server; `SecuredByPerimeter` answers
    unknown), `private-endpoint-present` (approved connections only; a
    virtual-network-injected PostgreSQL server answers unknown) and
    `managed-identity` (`identity.type`, optional `identityType` parameter),
    and the valued `tag-required` (`tag` parameter), `sku-allowed` (`field`
    parameter) and `region-allowed`. Valued detectors compare the reading with
    the claim's `eq`, `neq`, `in`, `exists`, `absent`, `gte` or `lte`
    expectation, case-insensitively and ignoring spaces for strings; a reader
    registered under `*` applies to every resource type. Tag names in
    selectors and decision scopes match case-insensitively, as Azure does.
  - The "production platform baseline" sample decision and acceptance
    scenario over all six detectors, with its golden verdicts; the sample
    estate gains a SQL server and a web app.
  - The tool catalogue of proposal section 16 minus the Full-only tools, with
    caller classes in `meta.caller`: `adr_get`, `adr_list`, `evidence_list`
    (no payloads), `evidence_get`, `drift_list`, `contradiction_list`,
    `review_list` and `review_get` for the model; `adr_accept` and
    `review_decide` for a person, taking an object id that is stored only as
    a hash, the approval carrying the hash of the evidence it rested on.
    `adr_create` now creates `draft` or `proposed` decisions only (the input
    schema says so), so acceptance is always a person's act. Tool refusals
    are `ToolError`s whose text starts with a content-free code. The ledger
    gains decision, evidence and proposal listing and update.
  - The Azure MCP host (`mcp_host/`): the pinned contract (version 3.0.0,
    seven namespaces, a read-only tool allow-list the contract test checks
    against the snapshot), the stdio host (the development model: the server
    as a child process, `AZURE_*` variables not passed through except
    `AZURE_TOKEN_CREDENTIALS`), the recorded host that replays
    `samples/azure-mcp`, the result-to-evidence mapping and the standard
    collection sequence; `CC_AZMCP_MODE` (`off`, `stdio`, `recorded`) and
    `CC_AZMCP_RECORDINGS`; `/api/health` `azureConnectivity` names the mode.
  - The engine normalises Azure MCP results by tool (`subscription_list`,
    `group_list`, `advisor_recommendation_list`, `policy_assignment_list`)
    into typed observation rows, and the `EvidenceDetector` shape reads
    them: `advisor-findings`, `retirement-exposure` (the drift engine opens
    a retirement-kind proposal with the date, the Advisor remediation and
    migration considerations) and `policy-assignment-present`.
  - Tools `review_propose` (model) and, only when a host is configured, the
    Full-only `collection_run_azure` (human, the one tool with
    `meta.callsAzure: true`). The "production platform observations" sample
    decision and acceptance scenario.
  - The release pipeline (ADR 0002): one workflow, `publish-core.yml`, started by a tag of the exact form
    `vMAJOR.MINOR.PATCH`, checks the tag against the package versions and the changelog, builds the engine wheel and
    sdist, verifies the wheel with `scripts/verify-core-wheel.py` (the engine present, no cloud SDK, no HTTP client, no
    Azure endpoint, pydantic the only requirement), attests provenance and the SBOM, creates the GitHub Release as a
    draft with the three files, checks them and only then makes it public. That wheel is what the AddOn's
    `core-update.yml` pins.
  - `src/cloud_crawler_appliance` 0.1.0: the edition guard that refuses
    secret-bearing credential variables, `CC_`-prefixed settings, the
    content-free log writer, an MCP server (streamable HTTP, stateless,
    `/mcp`) with `adr_create`, `evidence_ingest` and `drift_evaluate`, and a
    flat `/api/health`.
  - Tests: unit, security (startup refusal, no secrets or real identifiers),
    the zone-redundancy acceptance scenario in-process and over HTTP with a
    golden verdict file, and the Azure MCP Server 3.0.0 contract test with
    its committed `tools/list` snapshot (ADR 0001).
  - The hardened Dockerfile, hash-pinned runtime lock, SHA-pinned `ci.yml`
    and `security.yml`, Dependabot for the uv workspace, `CLAUDE.md`,
    ADRs 0001 to 0003, `VALIDATION.md`, fictional samples and the README.
- Repository created from the template; initialised for the Python stack;
  MIT license; security policy filled in.

- **Release version guard (ticket #7).** `scripts/check-release-version.py` fails when the engine's `pyproject.toml`, the appliance's `pyproject.toml`, the two `__version__` constants and the two `uv.lock` entries do not all name the same plain `X.Y.Z`. It runs in the `lint` job of `ci.yml` on every pull request and in `make lint`, so a version bump that misses a place is caught before anyone tags. For a `v*` tag, and in the dry run (`--rehearse`, which takes the tag to be `v` plus the version), `publish-core.yml` also requires that the tag is `v` plus that version, that `CHANGELOG.md` has exactly one section for it with a date that exists and is not in the future and with real entries (HTML comments and link reference definitions are not entries), that nothing is left under Unreleased (any letter case, with or without brackets), that the tagged commit is on `main`, and that `dist/` holds exactly the wheel and the sdist for that version with the same version inside the wheel. A date more than a week old is only a warning (the release page will show it). A `v*` tag can never be moved or deleted (ruleset "Protect release tags"), so these checks stop a wrong tag from producing a release instead of trying to undo it. 68 tests in `tests/unit/test_release_guard.py`.
- **Dry run and pre-tag check (ticket #7, ticket #16).** `publish-core.yml` can be started by hand (Run workflow) on `main`, and only on `main`: no tag, no release, nothing published. It takes the tag to be `v` plus the package version and runs the same changelog, ancestry and build checks a real tag runs, builds, verifies, writes the SBOM, keeps the three files as a workflow artifact and prints their sha256 and the release notes. Attestations go into the permanent public signing log, so they are created only when "attest" is ticked; a dry run with "attest" ticked, green in `build` and `attest` on the commit that will be tagged, is required before any tag. `scripts/pre-tag-check.py` checks this before the owner tags: the commit must be the tip of `origin/main` (or identical to it in `.github` and `scripts`) and such a dry run must exist for exactly that commit, because a tag on an older commit runs that commit's older workflow. The dry run cannot reproduce an older commit's workflow, nor the tag event itself (whether GitHub starts the workflow for the tag, and the token's behaviour in the release job). 26 tests in `tests/unit/test_pre_tag_check.py`.
- `tests/unit/test_workflows.py` (49 tests) pins the eight workflow files: SHA-pinned actions with a version comment, `ubuntu-26.04`, top-level `contents: read`, no `--clobber`, the tag filter (only `vMAJOR.MINOR.PATCH`), nothing published without a `v*` tag, the write and signing permissions only in the jobs that use them, a time limit on every release job, the guard wired in, and the coverage gate named in `ci.yml` matching `pyproject.toml`. `tests/unit/test_release_publish.py` (39 tests) runs the draft, check and publish steps and the attestation commands against a fake of `gh`.
- **Self-merging pull request, ready for the workflows that will need it.** The composite action `.github/actions/self-merging-pr` (the same file is in every HCW application repository) turns the files a job changed into one pull request on a fixed branch, opened with a short-lived GitHub App token scoped to this repository (Contents and Pull requests write), because `main` is protected by a ruleset that requires a pull request and a pull request opened with `GITHUB_TOKEN` neither is allowed here nor starts the required checks. It can turn on squash auto-merge and wait for the merge. `rehearse-self-merging-pr.yml` (Run workflow) rehearses it against a harmless file: by default it opens the pull request, turns on auto-merge, confirms the required checks start, and closes the pull request again; with `merge` ticked it really merges `.github/rehearsal.txt` once as the end-to-end proof. The credential is the repository-admin App (HCW Portfolio Admin) held by the `admin-ops` environment, an interim choice; `dependabot.yml` now also reads `.github/actions/*` so the action's pins stay current.

- `.github/workflows/repository-admin.yml` (pull request #19): a manual, owner-approved workflow for repository chores. Its tasks are `show-plan`,
  `protect-main`, `protect-release-tags` and `delete-merged-branches`; it runs in the `admin-ops` environment, does nothing unless `apply` is ticked, and uses a
  short-lived GitHub App token limited to this repository. No product code changed. The two rulesets it applied (main requires a pull request and the checks
  `lint`, `test`, `contract`, `pip-audit`, `secret-scan` and `image`; `v*` tags cannot be moved or deleted) are described in the README.
- README: a section "Is there a user interface?" (no: this edition is headless by design, the screens live in the website and the AddOn's pane) and a section on
  branch and tag protection. `docs/adr/README.md` gains an index of the three decisions.
- `docs/whats-new-upstream.md` in the AddOn repository (`HCW-CloudCrawler_AddOn`) records what changes here reach the AddOn; `CLAUDE.md` says to keep it current.

- `tests/security/test_no_secrets.py`: the GUID-scan test now also checks that `.pyc` and `.pyo` files outside a
  `__pycache__` folder are skipped, so the file-suffix filter is covered on its own.

- `CLAUDE.md`: owner-communication rule to give the exact text for every form field, always with a description.

- `CLAUDE.md`: a communication-style section (plain language, junior-administrator audience, step-by-step
  instructions, links).
- **A weekly scan of the container image, and a written record of the risks accepted** (ticket #15). The new workflow
  `image-scan.yml` builds the appliance image every Monday (05:37 UTC), on **Run workflow**, and on a pull request that
  changes `infrastructure/docker/`, `requirements.lock.txt` or the scan files. It runs `scripts/scan-image.sh`, which scans
  the image with Trivy 0.76.1 (pinned by digest, in a read-only container with no capabilities and no Docker socket) and
  **fails on a HIGH or CRITICAL vulnerability that has a fix available**. Vulnerabilities with no fix yet are listed in the
  new accepted-risk file `.trivyignore.yaml`; every entry has an id, a reason, an owner and an expiry date, and
  `tests/unit/test_image_scan.py` fails when one is missing or past its date. The first scan (2026-10-25) found 164
  findings in the Debian base image, none with a fix and none CRITICAL; the 44 HIGH ones are 8 distinct vulnerabilities,
  each recorded with a reason (proposed; the owner accepts them by merging). The Python packages had no findings. The scan
  is not one of the six required checks. `tests/unit/test_workflows.py` now lists `image-scan.yml` among the expected
  workflow files.
- Issue form "Work item (maintainers)" (`.github/ISSUE_TEMPLATE/work_item.yml`), for planned work with acceptance
  criteria, the way the portfolio's other repositories use it. The bug, feature and decision forms now also add the label
  `product:cloudcrawler`.
- **A documentation site on GitHub Pages, ready to switch on** (ticket #11). `scripts/build-pages.py` renders the
  README, `VALIDATION.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, the security policy and the ADRs into ten self-contained pages
  (one inline style sheet, no script, no external request, a viewport tag for phones, a dark theme) and then checks every
  internal link and `#fragment` in what it built; a broken one stops the build. Nothing is written twice, so the site says
  only what the repository says, and every page carries a "Not production" notice that matches `/api/health` reporting
  `production: false`. The new workflow `pages.yml` builds and checks on every pull request that touches those files, and
  deploys with `actions/configure-pages`, `actions/upload-pages-artifact` and `actions/deploy-pages` (pinned by commit, the
  `github-pages` environment, `pages: write` only in the deploy job) only on a push to `main` or a manual run and only when
  the repository variable `PAGES_ENABLED` is `true`. Until the owner enables Pages and sets that variable (README, "The
  documentation site"), the workflow publishes nothing and nothing becomes public. The build installs one new locked
  dependency group, `docs` (`markdown-it-py` 4.2.0, which `uv.lock` already held); it is not a default group, so the image
  and the engine are unchanged. The site has no separate pages yet for Installation, Configuration, Deployment,
  Operations, Testing or Troubleshooting: those are sections of the home page.

### Changed

- **`repository-admin.yml` can no longer lower the live rules by accident** (2026-10-25). Its `protect-main` and
  `protect-release-tags` tasks replace the whole ruleset with a list kept in the file, and that list was out of date:
  the live `Protect main` ruleset now needs one approving review, a code-owner review, approval of the last push and
  resolved review threads, and the live `Protect release tags` ruleset also blocks creating a tag and lets repository
  admins bypass it, while the file still said zero reviews and none of the rest. Running either task with "apply" would
  have switched all of that off without a word. Now both tasks read the live ruleset first and print what the update
  would remove or weaken and what it would add or change. With "apply" ticked they stop with an error, and change
  nothing, if the update would remove a rule, a required check, a bypass actor or a tag pattern, lower a number, or
  switch a protection off, unless the new "allow_weakening" box is ticked as well (it is off by default, and so is
  "apply"). A broken `REQUIRED_CHECKS` list (empty, not a list, a repeated or empty name) stops the task before
  anything is sent. The two payloads in the file now equal the live rulesets read on 2026-10-25 (the same six required
  checks as before), so an apply changes nothing today. New `tests/unit/test_repository_admin_required_checks.py`
  (51 tests): every required check must be a real job name in `ci.yml` or `security.yml` and equal an explicit list,
  the payloads must equal the live values, and the real step runs against a stand-in `gh` that answers from sample
  rulesets and records every call, including 16 one-setting-at-a-time weakenings that must each be refused. If you
  change the live ruleset, change `REQUIRED_CHECKS` and that test's lists in the same pull request. **Not verified: a
  real `protect-main` or `protect-release-tags` run (only the stand-in `gh` was used); after merging, run `show-plan`
  and `protect-main` without "apply" and check that both print "removes and weakens nothing".**
- Review round on the first pull request: `adr_create` refuses a claim its
  detector cannot evaluate (unknown detector, an expectation of the wrong
  shape, bad parameters) instead of failing every later `drift_evaluate`;
  `evidence_ingest` no longer takes `authenticated` from the caller, so
  handed-in evidence is always capped at 0.74 whatever its provenance
  claims; `CC_EVIDENCE_TTL_HOURS` now reaches observed evidence; the ledger
  closes an open contradiction as `fixed` when the same claim and resource
  evaluate `supported`; malformed private endpoint entries answer unknown;
  `gte`/`lte` expectations refuse booleans; `evidence_ingest` and
  `drift_evaluate` declare `idempotentHint: false`; every workflow checkout
  sets `persist-credentials: false`; the Dockerfile tolerates only the pip
  uninstall; the storage account naming exception is documented. The
  repository's own linters, as Qlty runs them, pass locally: bandit (the
  assert in `adr_accept` is an explicit check, the bind is annotated),
  yamllint (spaced one-line mappings allowed by `.yamllint.yaml`, long
  workflow lines wrapped), markdownlint and shellcheck.

- **Release pipeline (ticket #7, ticket #16).** One workflow, `publish-core.yml`, owns the whole release in one ordered path. It starts only for a tag of the exact form `vMAJOR.MINOR.PATCH` (a tag such as `vtest` or `v0.1.0-rc.1` starts nothing). `build` (read-only) runs the guard, builds the wheel and sdist with `--no-create-gitignore` (otherwise `dist/.gitignore` could become an attested subject; the flag exists in uv 0.11.32, the version the workflow installs), verifies the wheel, exports the SBOM with `uv export --locked`, and keeps the files, the release notes and a sha256 list as one workflow artifact. `attest` (the only job that can sign) attests provenance and the SBOM for the wheel and the sdist with `actions/attest` and verifies them, naming this workflow file, the tag and the commit (`--signer-workflow`, `--source-ref`, `--source-digest`), waiting up to about four minutes in total for a new attestation to become readable. `release` (the only job with repository write permission, for a tag only) checks the sha256 list, verifies the attestations again on the downloaded files, creates the GitHub Release as a draft with the three files, re-reads the draft by its id until all three are `uploaded`, checks that it holds exactly those files (and, where GitHub reports a sha256, that it matches; when GitHub reports none it says so, and integrity then rests on the sha256 list and the attestations), and only then makes it public. If any step fails nothing is public, and the job says how to remove a leftover draft. An existing release for the tag is never touched and no file is ever replaced. `pypi` runs only for a tag and only when `PYPI_ENABLED` is `true`. Every job has a time limit and every `gh` call is cut off after five minutes. The SBOM `cloud-crawler-core.cdx.json` is attested as a predicate of the wheel and the sdist, not as a subject of its own; the file on the release is covered by the sha256 list. The draft, publish and attestation steps live in `scripts/release-publish.py`.
- Dependencies: `pyjwt[crypto]==2.15.1` is now a direct, exactly pinned dependency of the appliance (host only, not the engine). It was already locked through the `mcp` SDK, so the resolved set is the same. `uv.lock` and `requirements.lock.txt` regenerated with `make lock`.
- `CLAUDE.md`: next ADR number is 0005.
- **Owner decisions of 2026-10-25 recorded** in [ADR 0004](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0004-entra-token-validation-on-api-and-mcp/), new section "Owner decisions": the `503` when the Entra signing keys cannot be fetched stays; `CC_AUTH_MODE=off` stays the default, with the warning and without a refusal to start; the loopback bind is the default and `0.0.0.0` only inside the image; any valid token for the configured tenant and audience may call the model tools (no client allow-list or role check yet). The README and `VALIDATION.md` now state these as decided, not open. No code changed. Ticket #8 stays open for the real-tenant check.
- `README.md`: the release section is a numbered checklist (changelog, mandatory dry run with attestations, pre-tag check, tag, check, first adoption in the AddOn, recovery) and says what the checks can and cannot do.
- `VALIDATION.md` records the checks run for the release on 2026-10-25 (tests, coverage, the appliance image, the SBOM, the action pins against the real tags, the workflow checks and the mutation check of the release tests) and what could not be run.
- AddOn note (for `HCW-CloudCrawler_AddOn`'s `docs/whats-new-upstream.md`, not edited from here): from `v0.1.0` the release carries a third asset, `cloud-crawler-core.cdx.json` (CycloneDX 1.5), and provenance and SBOM attestations for the wheel and sdist; the wheel's file name and URL pattern are unchanged, and `core-update.yml` needs no change. It stays inert until the AddOn's `pyproject.toml` has a `CORE_REF` line, so adopting `v0.1.0` is a first pin made by hand (README, "Adopting 0.1.0 in the AddOn"); the bump pull requests follow from then on. The release is made by one workflow, `publish-core.yml`, and the release page appears only once everything has been checked.

- Tests (ticket #13): the real-identifier scan in `tests/security/test_no_secrets.py` now asks git which files exist (`git ls-files --cached --others --exclude-standard`) instead of walking the folders, so ignored build output (bytecode caches, virtual environments) is never read, whatever the checkout path is. Where git is not available it falls back to the old walk with the same exclusions. What it catches is unchanged: the same folders, the same GUID rule, the same allow-list. Two new tests prove it: one plants a real-looking GUID in a throwaway git repository and in a checkout whose own folder name is a GUID (the scan must name it), and shows that an ignored cache holding the same GUID is not reported. Tests only; nothing reaches the lab edition.
- Coverage (ticket #17): `pyproject.toml` now omits test files (`*/tests/*`, `*/conftest.py`) from measurement, so `--cov=packages` no longer counts `packages/cloud-crawler-core/tests`. The honest figure, source files only, is 97.38 percent (233 tests). The minimum is raised from 85 to 96 percent in `pyproject.toml` and in the `--cov-fail-under` flag in `.github/workflows/ci.yml` (which overrides the file). New `tests/unit/test_main_entry.py` runs `python -m cloud_crawler_appliance` in-process: each of the five refused credential variables, a bad setting, the uvicorn start-up options, and the `__main__` guard (`__main__.py` 0 to 100 percent). `tests/unit/test_mcp_host.py` now covers the stdio host with a stand-in client (open, call, close, wrong or missing server version, error results) and the base host interface (`host.py` 79 to 99 percent). Tests and configuration only; nothing reaches the lab edition.
- `VALIDATION.md` re-run at `fc542be` on 2026-10-24 (218 tests, coverage 96.25 %, 59 files formatted, contract test, `pip-audit`, CI run 40101984078 including the `image` job). It now says plainly that the Dockerfile repeats the base image digest and does not read `infrastructure/docker/versions.env`, which is documentation only; the same note is in the header of `versions.env` (ticket #14). Documents only, so nothing reaches the lab edition.
- Dependencies: `httpx2` and `httpcore2` 2.15.1 → 2.16.0 in `uv.lock` and `requirements.lock.txt` (both arrive through the `mcp` SDK; `httpx2` requires one exact `httpcore2`). This replaces the open Dependabot pull requests #26 (`httpcore2`) and #27 (`httpx2`): each failed alone, `lint` because Dependabot does not regenerate `requirements.lock.txt` and `pip-audit` because the half-moved pair could not be installed. `.github/dependabot.yml` now groups the two. No public surface changed, so nothing reaches the lab edition. Verified: `make lint`, `uv run pytest -q --cov=packages --cov=src` (218 passed, coverage 96.25 %), `make test-contract` (1 passed against the real Azure MCP Server 3.0.0) and `pip-audit -r requirements.lock.txt --strict` (no known vulnerabilities).
- Dependencies: `pydantic` 2.14.0 → 2.14.1 (the exact pin in `pyproject.toml`) with `pydantic-core` 2.50.0 → 2.50.1 in `uv.lock` and `requirements.lock.txt`. This replaces the open Dependabot pull requests #3 and #4: #4 (`pydantic-core` alone) could not resolve because pydantic pins its core to one exact version. `.github/dependabot.yml` now groups `pydantic` and `pydantic-core` so they arrive in one pull request. The engine package's `pydantic>=2.14,<3` range is unchanged, so nothing reaches the lab edition. Verified: `make lint`, `uv run pytest -q --cov=packages --cov=src` (218 passed, coverage 96.25 %) and `make test-contract` (1 passed against the real Azure MCP Server 3.0.0).

- README: the repository layout lists `repository-admin`, and release step 1 now matches the changelog as it stands (the `## [0.1.0]` section already exists and
  nothing is tagged yet, so the `[Unreleased]` entries are folded into it on release day).
- `infrastructure/README.md` says plainly that the Dockerfile repeats the digest from `versions.env` and that nothing compares the two (ticket #14).
- `VALIDATION.md` re-run from `main` at `697cdc4` on 2026-10-24 (218 tests, coverage 96.25 percent, contract test and pip-audit clean, CI runs on that commit).
- `CLAUDE.md`: when a change reaches the AddOn, add an entry to the AddOn's `docs/whats-new-upstream.md` in the same change set, or say in the pull request why not.
- `codeql.yml` and `dependency-review.yml` use the same runner label as every other workflow (`ubuntu-26.04`, not `ubuntu-latest`). `publish-core.yml` no
  longer passes `--clobber`: attaching the wheel and sdist to a release fails if a file of the same name is already there, so a re-run cannot silently
  replace published files. It also writes a CycloneDX SBOM of the engine's locked runtime dependencies (`uv export --format cyclonedx1.5`), attaches it to
  the release and attests it with `actions/attest` v4.2.2 (SHA-pinned). Part of ticket #16.
- `VALIDATION.md` re-run from `main` at `fed357b` on 2026-10-24: current file counts, test and coverage numbers, CI evidence for the image job and the
  security workflows, no `v0.1.0` tag yet, the missing sign-in on `/api` and `/mcp` recorded as a limitation, and the dead reference to
  `docs/TEMPLATE.md` removed (ticket #14).
- `CLAUDE.md`: the form-filling rule now says secrets are never written in chat, pull requests, issues or documentation; the owner enters each secret
  only in the secure settings field or through a script that reads it from a file.
- **Leftover repository-template content removed or rewritten** (ticket #12). `.github/CODEOWNERS` lists the real owner
  and no placeholders. The folder `.github/templates/` (blog, gist, task and workflow-document templates) and the
  FinOps-finding and infrastructure-change issue forms were deleted: nothing here uses them. `CONTRIBUTING.md` now
  describes this repository (its commands, the pinned Azure MCP Server, the changelog rule, the plain-language rule, the
  AddOn rule, the image scan) instead of generic Terraform guidance. The pull request template's "Infrastructure changes
  only" section became "Image or workflow changes only" and gained the AddOn and changelog check boxes;
  `.github/copilot-instructions.md` no longer asks for Terraform plans. The README no longer says the repository was
  created from a template. The reminder to re-resolve the base image digest in `infrastructure/docker/versions.env` is
  resolved: the pinned digest still resolves to `python:3.14.8-slim-trixie` (checked 2026-10-25), and the file records that
  the tag has since been rebuilt, so moving the pin is a separate, reviewed change.

### Fixed

- `ci.yml`: the step that runs the tests was still named "85 percent coverage gate" although the gate has been 96 percent since ticket #17; the name and the header comment now say 96, and a test keeps the name, the flag and `pyproject.toml` in step.
- `tests/security/test_no_secrets.py`: the real-identifier scan no longer reads compiled bytecode caches (`__pycache__`, `.pyc`, `.pyo`). They embed the
  checkout's absolute path, so a checkout whose path contained a GUID (a temporary or CI directory) failed `test_no_real_guids_outside_placeholders`
  with dozens of false hits. The scan of source files is unchanged, and a new test proves both halves: caches are skipped, and a real-looking GUID in a
  source file is still reported (ticket #13).
