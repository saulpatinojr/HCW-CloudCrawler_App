"""publish-images.yml, pinned as tests: the push gate, the order of its steps, and the scripts it runs (ADR 0008,
decision 5).

A published image can be pulled by anyone at once and cannot be taken back, so what the workflow may and may not do
is written down here. A manual run is a dry run that can reach nothing outside the runner. Only a pushed
vMAJOR.MINOR.PATCH tag publishes, only while the repository variable DOCKERHUB_ENABLED is `true`, through Docker Hub's
OIDC connection (no stored password or token), and a digest gets a tag only after the proofs, the scan, the signature
and the verification of that same digest. These are static checks of the files, plus the scripts run against stand-ins
for `docker` and `curl`; they do not prove how GitHub, Docker Hub or Sigstore behave. No image was built or pushed by
these tests."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
NAME = "publish-images.yml"
BODY = (WORKFLOWS / NAME).read_text(encoding="utf-8").replace("\r\n", "\n")
# Comment lines are removed before anything is matched, so a comment can never satisfy or break an assertion. A
# trailing comment on a line of YAML stays; no assertion below depends on one.
CODE = "\n".join(line for line in BODY.split("\n") if not line.lstrip().startswith("#"))
HEAD, _, JOBS_TEXT = CODE.partition("\njobs:\n")
IMAGE = "docker.io/hybridcloudworks/img-cc-appliance-app"
TAG_FILTER = '  push:\n    tags: ["v[0-9]+.[0-9]+.[0-9]+"]\n'
PUBLISH_IF = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v') && vars.DOCKERHUB_ENABLED == 'true'"
DRY_RUN_IF = "github.event_name == 'workflow_dispatch'"
CONNECTION = "DOCKERHUB_OIDC_CONNECTIONID: ${{ vars.DOCKERHUB_CONNECTION }}"
PROOFS = 'bash scripts/image-proofs.sh "$CANDIDATE"'
SCAN = 'bash scripts/scan-image.sh "$CANDIDATE"'

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not on PATH")


def jobs() -> dict[str, str]:
    pieces = re.split(r"(?m)^(?=  [A-Za-z0-9_-]+:\s*$)", JOBS_TEXT)
    return {p.split(":", 1)[0].strip(): p for p in pieces if p.strip()}


def head_of(job: str) -> str:
    """The job's own lines before its steps: if, runs-on, timeout and permissions."""
    return jobs()[job].split("    steps:")[0]


def steps_of(job: str) -> list[str]:
    return re.split(r"(?m)^(?=      - )", jobs()[job])[1:]


def index_of(job: str, marker: str) -> int:
    found = [n for n, step in enumerate(steps_of(job)) if marker in step]
    assert len(found) == 1, f"{job}: expected exactly one step holding {marker!r}, found {len(found)}"
    return found[0]


def if_of(job: str) -> str:
    lines = re.findall(r"(?m)^    if: (.*)$", head_of(job))
    assert len(lines) == 1, f"{job} must have exactly one job-level `if:`"
    return lines[0]


# --- what starts the workflow -------------------------------------------------------------------------------------


def test_only_a_release_tag_or_a_manual_run_starts_it():
    on = HEAD.split("\non:\n", 1)[1].split("\npermissions:", 1)[0] + "\n"
    assert on == TAG_FILTER + "  workflow_dispatch:\n", "the triggers are a vMAJOR.MINOR.PATCH tag and Run workflow"
    for trigger in ("pull_request", "pull_request_target", "schedule", "workflow_run", "branches", "release:"):
        assert trigger not in HEAD, f"{trigger} must never start a workflow that can publish"
    assert "inputs:" not in HEAD, "a manual run takes no input: nothing typed into a form can steer a publish"


def test_the_tag_filter_is_the_one_the_engine_release_uses():
    assert TAG_FILTER in (WORKFLOWS / "publish-core.yml").read_text(encoding="utf-8"), "one tag, both releases"


def test_there_are_exactly_two_jobs():
    assert list(jobs()) == ["dry-run", "publish"]


# --- the push gate ------------------------------------------------------------------------------------------------


def test_the_publishing_job_runs_only_for_a_pushed_v_tag_and_only_with_the_switch_on():
    condition = if_of("publish")
    assert condition == PUBLISH_IF, "the push gate: a pushed v* tag AND DOCKERHUB_ENABLED, nothing else"
    assert "||" not in condition and "always()" not in condition and "!" not in condition
    assert "needs:" not in head_of("publish"), "nothing a dry run produced can reach the publishing job"


def test_the_dry_run_job_runs_only_for_a_manual_run_and_only_on_main():
    assert if_of("dry-run") == DRY_RUN_IF
    first = steps_of("dry-run")[0]
    assert "if: github.ref != 'refs/heads/main'" in first and "exit 1" in first and "::error::" in first


def test_the_two_conditions_can_never_both_be_true():
    assert if_of("publish").startswith("github.event_name == 'push' && "), "every term is joined with &&"
    assert if_of("dry-run") == "github.event_name == 'workflow_dispatch'", "one event cannot be both"


def test_the_dry_run_has_no_write_permission_no_login_no_push_and_no_signature():
    head, body = head_of("dry-run"), "".join(steps_of("dry-run"))
    assert "permissions:" not in head, "the dry run keeps the top-level contents: read and nothing else"
    for forbidden in (
        "id-token",
        "docker/login-action",
        "DOCKERHUB_OIDC",
        "DOCKERHUB_ORG",
        "vars.",
        "cosign",
        "sign-image.sh",
        "imagetools",
        "push: true",
        "push=true",
        "push-by-digest",
        "docker push",
        "${{ env.IMAGE }}",
        "$IMAGE",
        "${IMAGE",
    ):
        assert forbidden not in head + body, f"the dry run must not hold {forbidden!r}"
    build = steps_of("dry-run")[index_of("dry-run", "docker/build-push-action@")]
    assert "load: true" in build and "push: false" in build and "provenance: false" in build
    assert "tags: ${{ env.CANDIDATE }}" in build, "the dry run's image has a local name only"
    assert "Nothing was pushed, tagged or signed, and there was no Docker Hub login." in steps_of("dry-run")[-1]


def test_write_permissions_are_held_only_by_the_publishing_job():
    assert re.search(r"(?m)^permissions:\n  contents: read$", HEAD), "top-level permissions are contents: read"
    block = re.search(r"(?ms)^    permissions:\n((?:      .*\n)+)", head_of("publish") + "\n")
    grants = set(re.findall(r"(?m)^      ([a-z-]+: (?:read|write))(?: #.*)?$", block.group(1)))
    assert grants == {"contents: read", "id-token: write"}, "the token exchange and the signing certificate, no more"
    assert len(re.findall(r"(?m)^\s+id-token: write(?: #.*)?$", CODE)) == 1
    for never in ("contents: write", "packages: write", "attestations: write", "actions: write", "write-all"):
        assert never not in CODE, f"{never} is not needed: this workflow never writes to the repository"


def test_no_password_or_token_secret_is_referenced_anywhere():
    assert "secrets." not in BODY, "no stored secret: the login is the OIDC connection, the signature is keyless"
    for forbidden in ("password:", "DOCKERHUB_TOKEN", "DOCKERHUB_PASSWORD", "github.token", "GITHUB_TOKEN", "GH_TOKEN"):
        assert forbidden not in CODE, forbidden
    assert "COSIGN_PRIVATE_KEY" not in BODY and "COSIGN_PASSWORD" not in BODY and "--key" not in BODY
    logins = [s for s in steps_of("publish") if "docker/login-action@" in s]
    assert len(logins) == 2, "one login to push, a fresh one to sign and tag"
    for login in logins:
        assert CONNECTION in login and "registry: docker.io" in login and "username: ${{ env.DOCKERHUB_ORG }}" in login
        assert 'DOCKERHUB_OIDC_EXPIREIN: "900"' in login, "a token that lasts fifteen minutes"
    assert CODE.count("vars.DOCKERHUB_CONNECTION") == 3, "the two logins and the check that it is set"


def test_the_connection_id_is_checked_before_anything_is_built():
    first = steps_of("publish")[0]
    assert 'CONNECTION_ID: "${{ vars.DOCKERHUB_CONNECTION }}"' in first and "exit 1" in first
    assert index_of("publish", "DOCKERHUB_CONNECTION holds a connection id") == 0


def test_the_tag_is_checked_against_every_version_before_the_first_login():
    guard = index_of("publish", "scripts/check-release-version.py")
    step = steps_of("publish")[guard]
    assert 'check-release-version.py --tag "$REF_NAME" --ancestor-of origin/main' in step
    checkout = steps_of("publish")[index_of("publish", "actions/checkout@")]
    assert "fetch-depth: 0" in checkout, "the guard compares with origin/main"
    first_login = min(n for n, s in enumerate(steps_of("publish")) if "docker/login-action@" in s)
    assert guard < first_login, "a tag that disagrees with the versions never reaches Docker Hub"


# --- the order: push by digest, prove, scan, sign, verify, and only then tag ---------------------------------------


def test_the_image_is_built_once_and_pushed_by_digest_with_no_tag():
    builds = [s for s in steps_of("publish") if "docker/build-push-action@" in s]
    assert len(builds) == 1, "built once: the digest that is scanned is the digest that is published"
    build = builds[0]
    assert "outputs: type=image,name=${{ env.IMAGE }},push-by-digest=true,name-canonical=true,push=true" in build
    assert not re.search(r"(?m)^\s+tags:", build), "the build step gives the image no tag"
    assert "provenance: mode=max,version=v0.2" in build, "the schema the signing scripts read"
    assert "org.opencontainers.image.revision=${{ github.sha }}" in build, "the verification ties the digest to it"
    assert "file: infrastructure/docker/Dockerfile" in build
    assert "cache-from" not in CODE and "cache-to" not in CODE, "a release build takes nothing from a shared cache"


def test_the_tag_step_can_only_run_after_the_scan_and_the_signature_verification():
    order = [
        index_of("publish", "push-by-digest=true"),
        index_of("publish", 'docker pull "${IMAGE}@${DIGEST}"'),
        index_of("publish", PROOFS),
        index_of("publish", SCAN),
        index_of("publish", 'bash scripts/sign-image.sh "${IMAGE}@${DIGEST}"'),
        index_of("publish", 'bash scripts/verify-signed-image.sh "${IMAGE}@${DIGEST}"'),
        index_of("publish", "docker buildx imagetools create"),
    ]
    assert order == sorted(order) and len(set(order)) == len(order), (
        "push by digest, pull that digest, prove it, scan it, sign it, verify it, and only then tag it"
    )
    assert order[-1] == len(steps_of("publish")) - 2, "tagging is the last step before the summary"
    for step in steps_of("publish")[: order[-1] + 1]:
        assert "continue-on-error" not in step and not re.search(r"(?m)^        if:", step), (
            "no step before the tag may be skipped or allowed to fail"
        )
    assert "continue-on-error" not in CODE


def test_the_tag_step_tags_the_verified_digest_without_a_rebuild():
    tag = steps_of("publish")[index_of("publish", "docker buildx imagetools create")]
    commands = [line.strip() for line in tag.splitlines() if line.strip().startswith("docker ")]
    assert commands == [
        'docker buildx imagetools create --tag "${IMAGE}:${REF_NAME}" "${IMAGE}@${DIGEST}"',
        'docker buildx imagetools create --tag "${IMAGE}:sha-${GITHUB_SHA::7}" "${IMAGE}@${DIGEST}"',
    ], "the version tag first and on its own (once it exists a re-run is refused), then the commit tag"
    assert CODE.count("imagetools create") == 2, "one step gives a digest its tags"
    assert "set -euo pipefail" in tag
    assert "DIGEST: ${{ steps.build.outputs.digest }}" in tag
    assert "latest" not in CODE, "no floating tag is ever created"


# The steps that guard a publish, and the exact command each must run. A gate that ends in `|| true` is not a gate.
GATES = {
    "publish": {
        "This version is not already published": 'bash scripts/refuse-published-tag.sh "${IMAGE}:${REF_NAME}"',
        "Start-up proofs on the pushed digest": 'bash scripts/image-proofs.sh "$CANDIDATE"',
        "Trivy scan of the pushed digest": 'bash scripts/scan-image.sh "$CANDIDATE"',
        "Sign the digest with cosign": 'bash scripts/sign-image.sh "${IMAGE}@${DIGEST}"',
        "Verify the signature and the provenance": 'bash scripts/verify-signed-image.sh "${IMAGE}@${DIGEST}"',
        "The tag, the versions and the changelog agree": (
            'python scripts/check-release-version.py --tag "$REF_NAME" --ancestor-of origin/main'
        ),
    },
    "dry-run": {
        "Start-up proofs (refusals": 'bash scripts/image-proofs.sh "$CANDIDATE"',
        "Trivy scan of the image": 'bash scripts/scan-image.sh "$CANDIDATE"',
        "Every place that names the release version agrees": "python scripts/check-release-version.py",
    },
}


@pytest.mark.parametrize(("job", "title"), [(job, title) for job, gates in GATES.items() for title in gates])
def test_each_gate_step_runs_exactly_its_command_and_nothing_that_softens_it(job, title):
    step = steps_of(job)[index_of(job, f"- name: {title}")]
    runs = re.findall(r"(?m)^        run: (.*)$", step)
    assert runs == [GATES[job][title]], f"{job}: the step {title!r} must run exactly this one command"
    assert "run: |" not in step and "shell:" not in step, "a one-line command, in the default (fail-fast) shell"
    for softener in ("continue-on-error", "||", "; true", "set +e", "|| :", "exit 0"):
        assert softener not in step, f"{softener!r} would let the step pass when its command fails"
    assert not re.search(r"(?m)^        if:", step), "a gate is never conditional"


def test_no_step_of_the_workflow_can_swallow_a_failure():
    for softener in ("||", "set +e", "; true", "continue-on-error", "|| true", "exit 0"):
        assert softener not in CODE, f"{softener!r} does not belong in a workflow that publishes"
    for block in re.findall(r"(?m)^        run: \|\n((?:          .*\n|\n)+)", CODE):
        assert block.splitlines()[0].strip() == "set -euo pipefail", "every multi-line script fails fast"
    for step in steps_of("publish"):
        assert not re.search(r"(?m)^        if:", step), "no step of the publishing job is conditional"


def test_a_version_that_is_already_published_stops_the_job_before_anything_is_built():
    guard = index_of("publish", "scripts/refuse-published-tag.sh")
    step = steps_of("publish")[guard]
    assert 'env: { REF_NAME: "${{ github.ref_name }}" }' in step, "the tag arrives through env, never inline"
    assert "${{" not in next(line for line in step.splitlines() if "run:" in line)
    first_login = min(n for n, s in enumerate(steps_of("publish")) if "docker/login-action@" in s)
    build = index_of("publish", "push-by-digest=true")
    assert first_login < guard < build, "after the first login and before the build: nothing is pushed first"
    assert CODE.count("refuse-published-tag.sh") == 1 and "refuse-published-tag.sh" not in "".join(steps_of("dry-run"))


def test_the_proofs_and_the_scan_run_on_the_pushed_digest_itself():
    pull = steps_of("publish")[index_of("publish", 'docker pull "${IMAGE}@${DIGEST}"')]
    assert 'DIGEST: "${{ steps.build.outputs.digest }}"' in pull
    assert 'docker tag "${IMAGE}@${DIGEST}" "$CANDIDATE"' in pull, "the proofs and the scan read that exact digest"
    assert "^sha256:[0-9a-f]{64}$" in pull, "an empty digest stops the job"


def test_both_jobs_run_the_same_proofs_and_the_same_scan():
    for job in ("dry-run", "publish"):
        assert index_of(job, PROOFS) < index_of(job, SCAN)
    assert "trivy-action" not in CODE, "the scan is scripts/scan-image.sh, the one the weekly scan runs"


def test_the_signature_is_verified_for_this_workflow_this_tag_and_this_commit():
    verify = steps_of("publish")[index_of("publish", "verify-signed-image.sh")]
    assert "EXPECTED_REF: ${{ github.ref }}" in verify and "EXPECTED_REVISION: ${{ github.sha }}" in verify
    script = (ROOT / "scripts" / "verify-signed-image.sh").read_text(encoding="utf-8")
    assert (
        'IDENTITY="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/.github/workflows/publish-images.yml@${EXPECTED_REF}"'
        in script
    )
    assert 'ISSUER="https://token.actions.githubusercontent.com"' in script
    assert script.count('--certificate-identity "$IDENTITY"') == 2, "the signature and the provenance attestation"
    assert "actions/runs/${GITHUB_RUN_ID}/" in script, "the provenance must name this run"
    sign = (ROOT / "scripts" / "sign-image.sh").read_text(encoding="utf-8")
    assert 'cosign sign --yes "$REF"' in sign and "cosign attest --yes --type slsaprovenance02" in sign
    assert "--key" not in sign and "--key" not in script, "keyless: no signing key exists"


def test_cosign_is_installed_at_a_pinned_release_in_the_publishing_job_only():
    assert re.search(r"(?m)^  COSIGN_VERSION: v\d+\.\d+\.\d+$", HEAD)
    install = steps_of("publish")[index_of("publish", "sigstore/cosign-installer@")]
    assert 'cosign-release: "${{ env.COSIGN_VERSION }}"' in install


# --- one name, one workflow per job -------------------------------------------------------------------------------


def test_the_image_name_is_written_once():
    assert CODE.count(IMAGE) == 1 and f"  IMAGE: {IMAGE}\n" in HEAD
    assert "img-cc-appliance-app" not in CODE.replace(IMAGE, ""), "no second spelling of the name"
    for script in ("sign-image.sh", "verify-signed-image.sh", "image-proofs.sh"):
        text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        code = "\n".join(line for line in text.split("\n") if not line.lstrip().startswith("#"))
        assert "img-cc-appliance-app" not in code, f"{script} takes the name from the workflow"


def test_it_never_touches_the_github_release_or_the_engine_release_files():
    for forbidden in ("gh release", "release-publish.py", "upload-artifact", "download-artifact", "actions/attest"):
        assert forbidden not in CODE, f"{forbidden}: the GitHub Release belongs to publish-core.yml alone"
    core = (WORKFLOWS / "publish-core.yml").read_text(encoding="utf-8")
    assert "docker" not in core.lower().replace("no container image", ""), "publish-core.yml publishes no image"
    assert re.search(
        r"(?m)^concurrency:\n  group: publish-images-\$\{\{ github.ref \}\}\n  cancel-in-progress: false$", HEAD
    ), "its own group, so the two workflows on one tag never wait for or cancel each other"


def test_every_job_has_a_time_limit():
    for job in jobs():
        assert re.search(r"(?m)^    timeout-minutes: \d+$", head_of(job)), f"{job} could hang for six hours"


def test_the_summary_prints_the_digest_to_deploy_and_how_to_verify_it():
    last = steps_of("publish")[-1]
    assert 'echo "${IMAGE}@${DIGEST}"' in last and "cosign verify --certificate-identity" in last
    assert "publish-images.yml@refs/tags/${REF_NAME}" in last


# --- the scripts, run against stand-ins ---------------------------------------------------------------------------

needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq not on PATH")

GITHUB = {
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_REPOSITORY": "owner/repo",
    "GITHUB_RUN_ID": "42",
}
GOOD_REF = f"{IMAGE}@sha256:{'0' * 64}"


def run_script(name: str, *args: str, env: dict[str, str], path: Path | None = None):
    full = {"PATH": f"{path}{os.pathsep}{os.environ['PATH']}" if path else os.environ["PATH"], **env}
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / name), *args], cwd=ROOT, env=full, capture_output=True, text=True, timeout=120
    )


@pytest.fixture
def no_cosign(tmp_path):
    """A `cosign` and a `docker` that record being called: the refusals below must happen before either is reached."""
    log = tmp_path / "called.log"
    for tool in ("cosign", "docker"):
        script = tmp_path / tool
        script.write_text(f'#!/usr/bin/env bash\necho "{tool} $*" >> "{log}"\nexit 97\n', encoding="utf-8")
        script.chmod(0o755)
    return tmp_path, log


@needs_bash
@pytest.mark.parametrize("script", ["sign-image.sh", "verify-signed-image.sh"])
@pytest.mark.parametrize(
    "ref",
    [
        "",
        f"{IMAGE}:v0.1.2",
        f"{IMAGE}:latest",
        f"{IMAGE}@sha256:abc",
        f"docker.io/hcw-sample/other@sha256:{'0' * 64}",
        f"{IMAGE}-other@sha256:{'0' * 64}",
        f"ghcr.io/hybridcloudworks/img-cc-appliance-app@sha256:{'0' * 64}",
    ],
)
def test_the_signing_scripts_refuse_anything_but_a_digest_of_the_one_image(no_cosign, script, ref):
    path, log = no_cosign
    env = {"IMAGE": IMAGE, "EXPECTED_REF": "refs/tags/v0.1.2", "EXPECTED_REVISION": "a" * 40, **GITHUB}
    result = run_script(script, ref, env=env, path=path)
    assert result.returncode == 1 and "expects the digest reference" in result.stderr
    assert not log.exists(), "nothing was signed, verified or read from a registry"


@needs_bash
@pytest.mark.parametrize("script", ["sign-image.sh", "verify-signed-image.sh"])
def test_the_signing_scripts_need_the_image_name_from_the_workflow(no_cosign, script):
    path, log = no_cosign
    env = {"EXPECTED_REF": "refs/tags/v0.1.2", "EXPECTED_REVISION": "a" * 40, **GITHUB}
    result = run_script(script, GOOD_REF, env=env, path=path)
    assert result.returncode == 1 and "IMAGE must be the image name" in result.stderr and not log.exists()


@needs_bash
@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"EXPECTED_REF": "refs/heads/main"}, "EXPECTED_REF must be refs/tags/vMAJOR.MINOR.PATCH"),
        ({"EXPECTED_REF": "refs/tags/vtest"}, "EXPECTED_REF must be refs/tags/vMAJOR.MINOR.PATCH"),
        ({"EXPECTED_REF": ""}, "EXPECTED_REF must be refs/tags/vMAJOR.MINOR.PATCH"),
        ({"EXPECTED_REVISION": "abc1234"}, "EXPECTED_REVISION must be a full 40-character commit id"),
        ({"GITHUB_RUN_ID": ""}, "GITHUB_RUN_ID is not set"),
    ],
)
def test_the_verification_refuses_to_run_without_a_tag_ref_a_commit_and_a_run(no_cosign, change, words):
    path, log = no_cosign
    env = {"IMAGE": IMAGE, "EXPECTED_REF": "refs/tags/v0.1.2", "EXPECTED_REVISION": "a" * 40, **GITHUB, **change}
    result = run_script("verify-signed-image.sh", GOOD_REF, env=env, path=path)
    assert result.returncode == 1 and words in result.stderr and not log.exists()


@needs_bash
def test_a_digest_that_cosign_cannot_verify_fails_the_verification(no_cosign):
    path, log = no_cosign
    env = {"IMAGE": IMAGE, "EXPECTED_REF": "refs/tags/v0.1.2", "EXPECTED_REVISION": "a" * 40, **GITHUB}
    result = run_script("verify-signed-image.sh", GOOD_REF, env=env, path=path)
    assert result.returncode == 1 and "failed for" in result.stderr and "both timestamp policies" in result.stderr
    calls = log.read_text(encoding="utf-8")
    identity = "https://github.com/owner/repo/.github/workflows/publish-images.yml@refs/tags/v0.1.2"
    assert f"--certificate-identity {identity}" in calls
    assert "--certificate-oidc-issuer https://token.actions.githubusercontent.com" in calls


# image-proofs.sh against a stand-in `docker` and `curl`. The stand-ins answer the way a good image does; each test
# then changes one answer and expects the script to stop there.

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
args=" $* "
case "$1" in
  image) exit 0 ;;
  rm) exit 0 ;;
  run) ;;
  *) exit 64 ;;
esac
if [[ "$args" == *" --entrypoint python "*" --version "* ]]; then echo "Python ${FAKE_PYTHON}"; exit 0; fi
if [[ "$args" == *" id -u "* ]]; then echo "${FAKE_UID:-10001}"; exit 0; fi
if [[ "$args" == *" python -m pip --version "* ]]; then exit "${FAKE_PIP_EXIT:-1}"; fi
if [[ "$args" == *"command -v node"* ]]; then exit "${FAKE_NODE_EXIT:-1}"; fi
if [[ "$args" == *"command -v npx"* ]]; then exit "${FAKE_NPX_EXIT:-1}"; fi
if [[ "$args" == *"importlib.util"* ]]; then exit "${FAKE_SDK_EXIT:-0}"; fi
if [[ "$args" == *"yi_us|cp125"* ]]; then exit "${FAKE_YI_EXIT:-1}"; fi
if [[ "$args" == *"command -v sqlite3"* ]]; then exit "${FAKE_SQLITE_EXIT:-1}"; fi
if [[ "$args" == *"command -v dpkg-source"* ]]; then exit "${FAKE_DPKG_SOURCE_EXIT:-1}"; fi
if [[ "$args" == *" -d "* ]]; then echo "cid-$RANDOM"; exit 0; fi
if [[ "$args" == *"AZURE_CLIENT_SECRET=x"* ]]; then
  if [ "${FAKE_SECRET_HANGS:-0}" = 1 ]; then /bin/sleep 30; fi
  exit "${FAKE_SECRET_EXIT:-3}"
fi
if [ "${FAKE_BARE_HANGS:-0}" = 1 ]; then /bin/sleep 30; fi
exit "${FAKE_BARE_EXIT:-3}"
"""
FAKE_CURL = r"""#!/usr/bin/env bash
args=" $* "
if [[ "$args" == *"http_code"* ]]; then printf '%s' "${FAKE_STATUS:-401}"; exit 0; fi
if [[ "$args" == *":18080/"* ]]; then
  [ "${FAKE_LAB_DOWN:-0}" = 1 ] && exit 7
  printf '%s' "${FAKE_LAB_HEALTH:-{\"id\":\"cloud-crawler\",\"edition\":\"appliance\",\"auth\":\"off\"\}}"; exit 0
fi
printf '%s' "${FAKE_ENTRA_HEALTH:-{\"id\":\"cloud-crawler\",\"edition\":\"appliance\",\"auth\":\"entra\"\}}"
"""
PYTHON_VERSION = re.search(
    r"(?m)^PYTHON_VERSION=(.*)$", (ROOT / "infrastructure" / "docker" / "versions.env").read_text(encoding="utf-8")
).group(1)


@pytest.fixture
def stand_ins(tmp_path):
    for name, text in (("docker", FAKE_DOCKER), ("curl", FAKE_CURL), ("sleep", "#!/usr/bin/env bash\nexit 0\n")):
        script = tmp_path / name
        script.write_text(text, encoding="utf-8")
        script.chmod(0o755)
    return tmp_path, tmp_path / "docker.log"


def proofs(stand_ins, **answers: str):
    path, log = stand_ins
    env = {"FAKE_LOG": str(log), "FAKE_PYTHON": PYTHON_VERSION, "CC_PROOF_HEALTH_TRIES": "2", **answers}
    return run_script("image-proofs.sh", "hcw-sample-image:test", env=env, path=path), log


@needs_bash
def test_a_good_image_passes_every_proof_and_every_started_container_is_removed(stand_ins):
    result, log = proofs(stand_ins)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("ok: ") == 10 and "all image proofs passed" in result.stdout
    calls = log.read_text(encoding="utf-8").splitlines()
    started = [c for c in calls if " -d " in c]
    assert len(started) == 2
    assert all("-p 127.0.0.1:" in c for c in started), "the proof containers listen on this computer only"
    lab, entra = started
    assert "CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true" in lab and "--read-only" not in lab
    assert "--read-only --tmpfs /tmp" in entra and "CC_AUTH_MODE=entra" in entra, "sign-in on, read-only root"
    assert "00000000-0000-0000-0000-000000000002" in entra, "placeholder ids only"
    assert len([c for c in calls if c.startswith("docker rm -f cid-")]) >= 2


@needs_bash
@pytest.mark.parametrize(
    ("answers", "words"),
    [
        ({"FAKE_PYTHON": "3.14.0"}, "the image runs Python 3.14.0, but PYTHON_VERSION"),
        ({"FAKE_UID": "0"}, "the image runs as user 0, not 10001"),
        ({"FAKE_PIP_EXIT": "0"}, "pip is present in the image"),
        ({"FAKE_NODE_EXIT": "0"}, "node is present in the image"),
        ({"FAKE_NPX_EXIT": "0"}, "npx is present in the image"),
        ({"FAKE_SDK_EXIT": "1"}, "a cloud SDK (azure, msal or boto3) can be imported"),
        ({"FAKE_SQLITE_EXIT": "0"}, "the sqlite3 command-line shell is present in the image"),
        ({"FAKE_DPKG_SOURCE_EXIT": "0"}, "dpkg-source is present in the image"),
        ({"FAKE_YI_EXIT": "0"}, "the image has a yi_US, CP1255 or CP1258 locale, or its locale settings name one"),
        ({"FAKE_SECRET_EXIT": "0"}, "with AZURE_CLIENT_SECRET present the image exited 0, not 3"),
        ({"FAKE_SECRET_EXIT": "125"}, "with AZURE_CLIENT_SECRET present the image exited 125, not 3"),
        ({"FAKE_BARE_EXIT": "0"}, "with no sign-in and no opt-out the image exited 0, not 3"),
        ({"FAKE_LAB_DOWN": "1"}, "with the lab opt-out, /api/health did not answer"),
        ({"FAKE_LAB_HEALTH": '{"edition":"lab"}'}, "/api/health does not say edition appliance"),
        ({"FAKE_ENTRA_HEALTH": '{"auth":"off"}'}, "/api/health does not say auth entra"),
        ({"FAKE_STATUS": "200"}, "a request without a token was answered 200, not 401"),
    ],
)
def test_each_broken_promise_stops_the_proofs(stand_ins, answers, words):
    result, _ = proofs(stand_ins, **answers)
    assert result.returncode == 1, result.stdout + result.stderr
    assert words in result.stderr and "all image proofs passed" not in result.stdout


@needs_bash
@pytest.mark.parametrize(
    ("answers", "words"),
    [
        ({"FAKE_SECRET_HANGS": "1"}, "with AZURE_CLIENT_SECRET present the image was still running after 1 seconds"),
        ({"FAKE_BARE_HANGS": "1"}, "with no sign-in and no opt-out the image was still running after 1 seconds"),
    ],
)
def test_an_image_that_starts_where_it_must_refuse_fails_fast_instead_of_hanging(stand_ins, answers, words):
    result, log = proofs(stand_ins, CC_PROOF_REFUSAL_SECONDS="1", **answers)
    assert result.returncode == 1, result.stdout + result.stderr
    assert words in result.stderr and "(it did not refuse)" in result.stderr
    calls = log.read_text(encoding="utf-8")
    assert "docker rm -f cc-proof-refusal-" in calls, "the container that was left running is removed"


def test_the_refusal_proofs_have_a_time_limit_and_still_need_exit_three():
    script = (ROOT / "scripts" / "image-proofs.sh").read_text(encoding="utf-8")
    assert 'timeout "$REFUSAL_SECONDS" docker run --rm --name "$name" "$@" >/dev/null 2>&1 || code=$?' in script
    assert 'REFUSAL_SECONDS="${CC_PROOF_REFUSAL_SECONDS:-60}"' in script, "sixty seconds unless a test says otherwise"
    assert script.count('[ "$code" = "3" ] || fail') == 2, "both refusals must be exactly exit 3"
    for softer in ('[ "$code" != "0" ]', '"$code" = "124" ] ||', "-ne 0"):
        assert softer not in script


@needs_bash
def test_the_proofs_need_exactly_one_image_name():
    assert run_script("image-proofs.sh", env={}).returncode == 2
    assert run_script("image-proofs.sh", "a", "b", env={}).returncode == 2


def test_the_proofs_cover_what_the_image_job_of_ci_proves():
    """ci.yml's `image` job makes its proofs inline on every pull request; the release must not prove less."""
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8").split("\n  image:\n", 1)[1]
    script = (ROOT / "scripts" / "image-proofs.sh").read_text(encoding="utf-8")
    for marker in (
        "AZURE_CLIENT_SECRET=x",
        "python -m pip --version",
        "id -u",
        "10001",
        "CC_ALLOW_UNAUTHENTICATED_NON_LOOPBACK=true",
        '"edition":"appliance"',
        "CC_AUTH_MODE=entra",
        '"auth":"entra"',
        "401",
        "^PYTHON_VERSION=",
        "command -v sqlite3",
        "command -v dpkg-source",
        "yi_us|cp125[58]",
        "l=$(locale -a) || exit 0",
        LOCALE_SETTINGS_CASE,
    ):
        assert marker in ci, f"ci.yml's image job no longer holds {marker!r}; update this list with it"
        assert marker in script, f"scripts/image-proofs.sh lost the proof marked by {marker!r}"
    assert "--read-only --tmpfs /tmp" in script, "the read-only start (ADR 0008, decision 4.3)"


LOCALE_SETTINGS_CASE = '"${LANG:-}${LC_ALL:-}${LC_CTYPE:-}" in *[Yy][Ii]_[Uu][Ss]*|*[Cc][Pp]125[58]*) exit 0;;'
LOCALE_GUARD = re.compile(r"sh -c '(l=\$\(locale -a\).*?exit 1)'")


def locale_guards() -> dict[str, str]:
    """The `sh -c` program of proof 4c, as ci.yml's image job and scripts/image-proofs.sh each hold it."""
    found = {}
    for name, body in (
        ("ci.yml", (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")),
        ("image-proofs.sh", (ROOT / "scripts" / "image-proofs.sh").read_text(encoding="utf-8")),
    ):
        matches = LOCALE_GUARD.findall(body)
        assert len(matches) == 1, f"{name} should hold exactly one locale guard, found {len(matches)}"
        found[name] = matches[0]
    return found


def run_locale_guard(program: str, tmp_path: Path, listed: str, settings: dict[str, str], listing_fails=False):
    """Run the guard with a stand-in `locale` that lists `listed`; exit 0 means 'unsafe', as inside `docker run`."""
    fake = tmp_path / "locale"
    fake.write_text("#!/bin/sh\n" + ("exit 1\n" if listing_fails else f"printf '%s\\n' {listed}\n"), encoding="utf-8")
    fake.chmod(0o755)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", **settings}
    return subprocess.run(["sh", "-c", program], env=env, capture_output=True, text=True, timeout=30).returncode


def test_both_copies_of_the_locale_guard_are_the_same_program():
    guards = locale_guards()
    assert guards["ci.yml"] == guards["image-proofs.sh"]
    assert LOCALE_SETTINGS_CASE in guards["ci.yml"]


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh not on PATH")
@pytest.mark.parametrize("name", ["ci.yml", "image-proofs.sh"])
@pytest.mark.parametrize(
    ("listed", "settings", "listing_fails", "unsafe"),
    [
        ("C C.utf8 POSIX", {}, False, False),
        ("C C.utf8 POSIX", {"LANG": "C.UTF-8"}, False, False),
        ("C C.utf8 POSIX yi_US.cp1255", {}, False, True),
        ("C C.utf8 POSIX vi_VN.cp1258", {}, False, True),
        ("C C.utf8 POSIX", {"LANG": "yi_US.CP1255"}, False, True),
        ("C C.utf8 POSIX", {"LC_ALL": "yi_us"}, False, True),
        ("C C.utf8 POSIX", {"LC_CTYPE": "vi_VN.CP1258"}, False, True),
        ("C C.utf8 POSIX", {"LANG": "vi_VN.cp1258"}, False, True),
        ("C C.utf8 POSIX", {"LC_CTYPE": "xx.Cp1255"}, False, True),
        ("", {}, True, True),
    ],
)
def test_the_locale_guard_stops_every_way_cp1255_or_cp1258_can_be_active(
    tmp_path, name, listed, settings, listing_fails, unsafe
):
    code = run_locale_guard(locale_guards()[name], tmp_path, listed, settings, listing_fails)
    assert (code == 0) is unsafe, f"{name}: locale -a {listed!r} with {settings} gave exit {code}"


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh not on PATH")
@pytest.mark.parametrize("settings", [{"LANG": "vi_VN.CP1258"}, {"LC_ALL": "yi_us"}, {"LC_CTYPE": "vi_VN.cp1258"}])
def test_the_old_settings_pattern_missed_cp1258_and_lower_case_yi_us(tmp_path, settings):
    """The pattern before this change; kept here so the test above is known to bite on what it fixed."""
    old = locale_guards()["ci.yml"].replace("*[Yy][Ii]_[Uu][Ss]*|*[Cc][Pp]125[58]*)", "*yi_US*|*[Cc][Pp]1255*)")
    assert run_locale_guard(old, tmp_path, "C C.utf8 POSIX", settings) == 1, "the old pattern let it through"


def test_the_new_scripts_are_plain_bash_with_strict_mode():
    for name in ("image-proofs.sh", "sign-image.sh", "verify-signed-image.sh", "refuse-published-tag.sh"):
        text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert text.startswith("#!/usr/bin/env bash\n") and "\nset -euo pipefail\n" in text, name
        assert "\r" not in text and "curl -k" not in text and "--insecure" not in text, name


def test_the_readme_gives_the_owner_the_names_the_workflow_uses():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in (
        "## Releasing the image",
        "img-cc-appliance-app",
        "cnt-cc-appliance-app",
        "rule-cc-release",
        "repo:saulpatinojr@34853639/HCW-CloudCrawler_App@1427952504:ref:refs/tags/v*",
        "gh variable set DOCKERHUB_ENABLED --body true --repo saulpatinojr/HCW-CloudCrawler_App",
        "gh workflow run publish-images.yml --repo saulpatinojr/HCW-CloudCrawler_App --ref main",
    ):
        assert needle in readme, needle
    assert (
        textwrap.dedent(
            """\
        Cloud Crawler appliance image, published by HCW-CloudCrawler_App."""
        )
        in readme
    )


# --- scripts/refuse-published-tag.sh: a published version is never rebuilt or moved --------------------------------

FAKE_REGISTRY_CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$FAKE_LOG"
args=" $* "
if [[ "$args" == *"auth.docker.io/token"* ]]; then
  [ "${FAKE_TOKEN_EXIT:-0}" = 0 ] || exit "$FAKE_TOKEN_EXIT"
  printf '%s' "${FAKE_TOKEN_JSON-{\"token\":\"hcw-sample-read-token\"\}}"
  exit 0
fi
if [[ "$args" == *"registry-1.docker.io/v2/"* ]]; then
  [ "${FAKE_REGISTRY_EXIT:-0}" = 0 ] || exit "$FAKE_REGISTRY_EXIT"
  printf '%s' "${FAKE_STATUS:-404}"
  exit 0
fi
exit 64
"""


@pytest.fixture
def registry(tmp_path):
    script = tmp_path / "curl"
    script.write_text(FAKE_REGISTRY_CURL, encoding="utf-8")
    script.chmod(0o755)
    return tmp_path, tmp_path / "curl.log"


def published(registry, ref=f"{IMAGE}:v0.1.2", image=IMAGE, **answers: str):
    path, log = registry
    env = {"FAKE_LOG": str(log), **answers}
    if image is not None:
        env["IMAGE"] = image
    return run_script("refuse-published-tag.sh", ref, env=env, path=path), log


@needs_bash
@needs_jq
def test_a_version_that_is_not_published_yet_may_go_on(registry):
    result, log = published(registry, FAKE_STATUS="404")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"ok: {IMAGE}:v0.1.2 is not published yet" in result.stdout
    calls = log.read_text(encoding="utf-8")
    assert "scope=repository:hybridcloudworks/img-cc-appliance-app:pull" in calls, "a read-only token for this image"
    assert "https://registry-1.docker.io/v2/hybridcloudworks/img-cc-appliance-app/manifests/v0.1.2" in calls
    assert "--head" in calls, "a HEAD request: nothing is downloaded"
    assert "hcw-sample-read-token" not in result.stdout + result.stderr, "the token is never printed"


@needs_bash
@needs_jq
def test_a_version_that_is_already_published_is_refused_and_says_nothing_was_changed(registry):
    result, _ = published(registry, FAKE_STATUS="200")
    assert result.returncode == 1
    assert "this version is already published; nothing was changed" in result.stderr
    assert "is not published yet" not in result.stdout


@needs_bash
@needs_jq
@pytest.mark.parametrize(
    ("answers", "words"),
    [
        ({"FAKE_STATUS": "401"}, "the registry answered HTTP 401"),
        ({"FAKE_STATUS": "403"}, "the registry answered HTTP 403"),
        ({"FAKE_STATUS": "429"}, "the registry answered HTTP 429"),
        ({"FAKE_STATUS": "500"}, "the registry answered HTTP 500"),
        ({"FAKE_STATUS": "503"}, "the registry answered HTTP 503"),
        ({"FAKE_STATUS": "301"}, "the registry answered HTTP 301"),
        ({"FAKE_STATUS": "000"}, "the registry answered HTTP 000"),
        ({"FAKE_STATUS": ""}, "the registry answered HTTP "),
        ({"FAKE_REGISTRY_EXIT": "6"}, "the registry did not answer"),
        ({"FAKE_REGISTRY_EXIT": "28"}, "the registry did not answer"),
        ({"FAKE_TOKEN_EXIT": "22"}, "Docker Hub gave no read token"),
        ({"FAKE_TOKEN_JSON": "{}"}, "the read token answer held no token"),
        ({"FAKE_TOKEN_JSON": '{"token":""}'}, "the read token answer held no token"),
        ({"FAKE_TOKEN_JSON": "<html>busy</html>"}, "the read token answer"),
    ],
)
def test_not_being_able_to_tell_is_a_failure_and_never_reads_as_not_published(registry, answers, words):
    if answers.get("FAKE_STATUS") == "":
        answers = {"FAKE_STATUS": " "}
    result, _ = published(registry, **answers)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "could not tell whether" in result.stderr and words.strip() in result.stderr
    assert "Nothing was built, pushed or changed" in result.stderr
    assert "is not published yet" not in result.stdout, "fail closed"


@needs_bash
@pytest.mark.parametrize(
    "ref",
    [
        "",
        IMAGE,
        f"{IMAGE}:latest",
        f"{IMAGE}:vtest",
        f"{IMAGE}:v0.1",
        f"{IMAGE}:v0.1.2-rc.1",
        f"{IMAGE}@sha256:{'0' * 64}",
        "docker.io/hcw-sample/other:v0.1.2",
        f"{IMAGE}-other:v0.1.2",
        f"{IMAGE}:v0.1.2/../../x",
    ],
)
def test_the_guard_only_looks_at_a_version_tag_of_the_one_image(registry, ref):
    result, log = published(registry, ref=ref)
    assert result.returncode == 2 and "expects" in result.stderr
    assert not log.exists(), "nothing was asked of Docker Hub"


@needs_bash
def test_the_guard_needs_the_image_name_from_the_workflow(registry):
    result, log = published(registry, image=None)
    assert result.returncode == 2 and "usage:" in result.stderr and not log.exists()
    result, log = published(registry, image="ghcr.io/hybridcloudworks/img-cc-appliance-app")
    assert result.returncode == 2 and not log.exists()


def test_only_two_status_codes_decide_and_everything_else_fails_closed():
    script = (ROOT / "scripts" / "refuse-published-tag.sh").read_text(encoding="utf-8")
    cases = script.split('case "$status" in', 1)[1].split("esac", 1)[0]
    assert re.findall(r"(?m)^  (\S+)\)$", cases) == ["404", "200", "429", "*"], (
        "404 goes on, 200 refuses, 429 and the rest cannot tell"
    )
    too_many = cases.split("  429)", 1)[1].split("  *)", 1)[0]
    assert too_many.count("cannot_tell ") == 1 and "the registry answered HTTP 429" in too_many, (
        "429 cannot tell either; it only says where to look"
    )
    go_on = cases.split("  200)", 1)[0]
    assert "exit" not in go_on, "only the 404 branch falls through to a normal end"
    assert "exit 1" in cases.split("  200)", 1)[1].split("  429)", 1)[0]
    assert 'cannot_tell "the registry answered HTTP ${status}"' in cases.split("  *)", 1)[1]
    assert re.search(r"(?m)^cannot_tell\(\) \{\n(?:  .*\n)+?  exit 1\n\}", script), "cannot_tell always exits 1"
    for line in script.splitlines():
        if not line.lstrip().startswith("#"):
            assert "|| true" not in line and "|| :" not in line and "set +e" not in line
            assert "-k " not in line and "--insecure" not in line


# --- the signing scripts, with cosign succeeding and the facts wrong ------------------------------------------------
# The stand-in cosign always "verifies". These tests prove the scripts' own checks, made after cosign said yes: the
# digest in the signature, the subject and the builder in the provenance, and the commit label in the image.

import base64  # noqa: E402
import json  # noqa: E402

DIGEST_HEX = "ab" * 32
SIGNED_REF = f"{IMAGE}@sha256:{DIGEST_HEX}"
COMMIT = "c" * 40
THIS_RUN = "https://github.com/owner/repo/actions/runs/42/attempts/1"
OTHER_RUN = "https://github.com/owner/repo/actions/runs/41/attempts/1"
FAKE_COSIGN = r"""#!/usr/bin/env bash
echo "cosign $*" >> "$FAKE_LOG"
case "$1" in
  sign) exit 0 ;;
  attest) exit 0 ;;
  verify) cat "$FAKE_DIR/signatures.json"; exit 0 ;;
  verify-attestation) cat "$FAKE_DIR/attestations.jsonl"; exit 0 ;;
esac
exit 64
"""
FAKE_BUILDX = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
args=" $* "
if [[ "$args" == *".Provenance"* ]]; then cat "$FAKE_DIR/provenance.json"; exit 0; fi
if [[ "$args" == *".Image"* ]]; then cat "$FAKE_DIR/image.json"; exit 0; fi
exit 64
"""


def statement(
    *,
    subject: str = DIGEST_HEX,
    builder: str | None = THIS_RUN,
    kind: str = "https://slsa.dev/provenance/v0.2",
) -> dict:
    predicate = {} if builder is None else {"builder": {"id": builder}}
    return {"predicateType": kind, "subject": [{"name": IMAGE, "digest": {"sha256": subject}}], "predicate": predicate}


@pytest.fixture
def signed(tmp_path):
    """A directory of stand-ins that describe a correctly signed image; a test overwrites one file to break one fact."""
    for name, text in (("cosign", FAKE_COSIGN), ("docker", FAKE_BUILDX)):
        script = tmp_path / name
        script.write_text(text, encoding="utf-8")
        script.chmod(0o755)

    def write(
        *,
        signature_digest: str = f"sha256:{DIGEST_HEX}",
        statements: list[dict] | None = None,
        revision: str | None = COMMIT,
        provenance: dict | str | None = None,
    ) -> None:
        signatures = [{"critical": {"image": {"docker-manifest-digest": signature_digest}}}]
        (tmp_path / "signatures.json").write_text(json.dumps(signatures), encoding="utf-8")
        lines = [
            json.dumps({"payload": base64.b64encode(json.dumps(one).encode()).decode()})
            for one in ([statement()] if statements is None else statements)
        ]
        (tmp_path / "attestations.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        labels = {} if revision is None else {"org.opencontainers.image.revision": revision}
        (tmp_path / "image.json").write_text(json.dumps({"config": {"Labels": labels}}), encoding="utf-8")
        shown = {"SLSA": {"builder": {"id": THIS_RUN}, "buildType": "x"}} if provenance is None else provenance
        text = shown if isinstance(shown, str) else json.dumps(shown)
        (tmp_path / "provenance.json").write_text(text, encoding="utf-8")

    write()
    return tmp_path, write


def signing_env(directory: Path) -> dict[str, str]:
    return {
        "IMAGE": IMAGE,
        "EXPECTED_REF": "refs/tags/v0.1.2",
        "EXPECTED_REVISION": COMMIT,
        "FAKE_DIR": str(directory),
        "FAKE_LOG": str(directory / "calls.log"),
        **GITHUB,
    }


def verify(directory: Path):
    return run_script("verify-signed-image.sh", SIGNED_REF, env=signing_env(directory), path=directory)


def sign(directory: Path):
    return run_script("sign-image.sh", SIGNED_REF, env=signing_env(directory), path=directory)


@needs_bash
@needs_jq
def test_a_correctly_signed_image_passes_the_verification(signed):
    directory, _ = signed
    result = verify(directory)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Provenance subject is sha256:{DIGEST_HEX}, built by {THIS_RUN}" in result.stdout
    assert f"Revision label {COMMIT} matches the commit" in result.stdout
    assert result.stdout.rstrip().endswith("provenance attached"), "the last line is the verdict"


@needs_bash
@needs_jq
@pytest.mark.parametrize(
    ("change", "words"),
    [
        # (a) the image was built from another commit, or says nothing about its commit
        ({"revision": "d" * 40}, "org.opencontainers.image.revision label is"),
        ({"revision": None}, "org.opencontainers.image.revision label is ''"),
        ({"revision": COMMIT[:7]}, "org.opencontainers.image.revision label is"),
        # (b) the provenance is about another image, was built by another run, or is not provenance of this kind
        ({"statements": [statement(subject="cd" * 32)]}, "No provenance statement names"),
        ({"statements": [statement(builder=OTHER_RUN)]}, "No provenance statement names"),
        ({"statements": [statement(builder="https://github.com/other/repo/actions/runs/42/attempts/1")]}, "No prov"),
        ({"statements": [statement(builder="https://github.com/owner/repo/actions/runs/420/attempts/1")]}, "No prov"),
        ({"statements": [statement(builder=None)]}, "No provenance statement names"),
        ({"statements": [statement(kind="https://slsa.dev/provenance/v1")]}, "No provenance statement names"),
        ({"statements": []}, "cosign reported no provenance attestation"),
        # the signature cosign accepted is for another digest
        ({"signature_digest": "sha256:" + "cd" * 32}, "cosign reported no signature on exactly"),
    ],
)
def test_cosign_saying_yes_is_not_enough_when_a_fact_is_wrong(signed, change, words):
    directory, write = signed
    write(**change)
    result = verify(directory)
    assert result.returncode == 1, result.stdout + result.stderr
    assert words in result.stderr
    assert "Verified " not in result.stdout, "no verdict line for a digest that failed a check"


@needs_bash
@needs_jq
def test_one_good_statement_among_wrong_ones_is_accepted_and_a_wrong_one_alone_is_not(signed):
    directory, write = signed
    write(statements=[statement(builder=OTHER_RUN), statement()])
    assert verify(directory).returncode == 0, "the statement for this digest and this run is among them"
    write(statements=[statement(builder=OTHER_RUN), statement(subject="cd" * 32)])
    assert verify(directory).returncode == 1, "neither statement is about this digest AND this run"


@needs_bash
@needs_jq
def test_signing_attaches_the_provenance_only_when_it_names_this_run(signed):
    directory, _ = signed
    result = sign(directory)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = (directory / "calls.log").read_text(encoding="utf-8")
    assert f"cosign sign --yes {SIGNED_REF}" in calls
    assert "cosign attest --yes --type slsaprovenance02 --predicate" in calls and calls.rstrip().endswith(SIGNED_REF)


@needs_bash
@needs_jq
@pytest.mark.parametrize(
    ("provenance", "words"),
    [
        # (c) the builder is not this run
        ({"SLSA": {"builder": {"id": OTHER_RUN}}}, "does not name this run"),
        ({"SLSA": {"builder": {"id": "https://github.com/other/repo/actions/runs/42/attempts/1"}}}, "does not name"),
        ({"SLSA": {"builder": {"id": "https://github.com/owner/repo/actions/runs/420/attempts/1"}}}, "does not name"),
        ({"SLSA": {"builder": {}}}, "does not name this run"),
        ({"SLSA": {"buildType": "x"}}, "does not name this run"),
        # the provenance has the newer shape, or is missing
        ({"SLSA": {"buildDefinition": {}, "runDetails": {"builder": {"id": THIS_RUN}}}}, "is SLSA v1"),
        # the newer shape is refused for itself, even when something in it names this run
        ({"SLSA": {"buildDefinition": {}, "builder": {"id": THIS_RUN}}}, "is SLSA v1"),
        ("null", "No BuildKit provenance found"),
        ({"linux/amd64": {"SBOM": {}}}, "No BuildKit provenance found"),
    ],
)
def test_signing_refuses_to_attach_provenance_that_is_not_this_runs(signed, provenance, words):
    directory, write = signed
    write(provenance=provenance)
    result = sign(directory)
    assert result.returncode == 1, result.stdout + result.stderr
    assert words in result.stderr
    calls = (directory / "calls.log").read_text(encoding="utf-8")
    assert "cosign attest" not in calls, "nothing is attested for provenance that failed the check"
    assert "Signed " not in result.stdout
