"""The weekly reminder before an accepted-risk entry of `.trivyignore.yaml` reaches its review date.

`.github/workflows/register-expiry.yml` reads the register every Monday and opens one issue, labelled
`image-scan-register`, when an entry is due within 14 days. The first tests read the workflow as text (the repository
has no YAML library); `workflow_problems` lists what is wrong with it, and the mutation test proves each check bites.
The last tests take the bash of its one `run:` step and execute it against the real register and against made-up
ones, with stand-in `gh` and `date` programs on PATH and the real `yq` (mikefarah's, which GitHub's Ubuntu runners
ship); they are skipped only where `yq --version` does not say mikefarah. They do not prove how GitHub's runner or the
`gh` program behave; the first scheduled run does."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "register-expiry.yml"
REGISTER = ROOT / ".trivyignore.yaml"
LABEL = "image-scan-register"
ON_BLOCK = 'on:\n  schedule:\n    - cron: "41 3 * * 1"\n  workflow_dispatch:\npermissions: {}\n'
JOB_PERMISSIONS = "    permissions:\n      contents: read\n      issues: write\n    steps:\n"


def workflow() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def run_blocks(body: str) -> list[str]:
    """Each `run: |` block, without the indentation YAML strips."""
    blocks = []
    for match in re.finditer(r"(?m)^( *)run: \|\n((?:\1  .*\n|\n)+)", body):
        blocks.append(textwrap.dedent(match.group(2)))
    return blocks


def workflow_problems(body: str) -> list[str]:
    found = []
    if ON_BLOCK not in body:
        found.append("triggers are not exactly the Monday schedule and a manual run, with empty top-level permissions")
    if re.search(r"(?m)^  (push|pull_request\w*|workflow_run|issues|issue_comment):", body):
        found.append("another trigger")
    if not re.search(r"(?m)^permissions: \{\}$", body.partition("\njobs:\n")[0]):
        found.append("top-level permissions are not empty")
    if body.count("permissions:") != 2 or JOB_PERMISSIONS not in body:
        found.append("the job's permissions are not exactly contents: read and issues: write")
    for target in re.findall(r"(?m)^\s*(?:- )?uses:\s*(\S+)", body):
        if not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", target):
            found.append(f"{target} is not pinned to a full commit SHA")
    if "runs-on: ubuntu-26.04\n" not in body:
        found.append("the job does not run on ubuntu-26.04 like the other workflows")
    if "cancel-in-progress: false" not in body:
        found.append("a run may be cancelled half-way")
    blocks = run_blocks(body)
    if len(blocks) != 1:
        found.append(f"expected one run block, found {len(blocks)}")
        return found
    script = blocks[0]
    if any("${{" in block for block in blocks):
        found.append("a ${{ }} expression inside run: (template injection)")
    for needle, what in (
        ("set -euo pipefail", "strict mode"),
        ("register=.trivyignore.yaml", "the register file"),
        ("date -u -d '+14 days' +%F", "the 14-day window"),
        (f"label={LABEL}", "the label"),
    ):
        if needle not in script:
            found.append(f"the step lost {what}")
    count = 'open="$(gh issue list --label "$label" --state open --json number --jq length)"'
    listed, created = script.find(count), script.find("gh issue create")
    if listed < 0 or created < 0 or listed > created:
        found.append("the step does not look for an open issue before it creates one")
    return found


def test_the_workflow_is_sound():
    assert WORKFLOW.exists()
    assert workflow_problems(workflow()) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("  workflow_dispatch:\n", "  workflow_dispatch:\n  push:\n", "another trigger"),
        ('    - cron: "41 3 * * 1"\n', "", "triggers are not exactly"),
        ("permissions: {}\n", "permissions:\n  contents: read\n", "top-level permissions are not empty"),
        ("      issues: write\n", "      issues: write\n      pull-requests: write\n", "the job's permissions"),
        ("      contents: read\n", "      contents: write\n", "the job's permissions"),
        ("@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7", "@v7", "is not pinned to a full commit SHA"),
        ("cancel-in-progress: false", "cancel-in-progress: true", "cancelled half-way"),
        ("https://github.com/$GH_REPO/blob", "https://github.com/${{ github.repository }}/blob", "template injection"),
        ("register=.trivyignore.yaml", "register=other.yaml", "the register file"),
        ("'+14 days'", "'+7 days'", "the 14-day window"),
        ("label=image-scan-register", "label=other", "the label"),
        ("--state open --json number --jq length", "--state all --json number --jq length", "look for an open issue"),
        ("runs-on: ubuntu-26.04", "runs-on: ubuntu-24.04", "ubuntu-26.04"),
    ],
)
def test_each_way_the_workflow_can_be_wrong_is_reported(old, new, expected):
    body = workflow()
    assert old in body, f"the mutation no longer applies: {old!r}"
    assert any(expected in p for p in workflow_problems(body.replace(old, new, 1)))


def test_a_workflow_without_its_run_step_is_reported():
    body = workflow().replace("run: |", "shell: bash")
    assert any("expected one run block" in p for p in workflow_problems(body))


# Running the step. `gh` and `date` are stand-ins; `yq` is the real one (the scheduled runner ships it).

FAKE_GH = r"""#!/usr/bin/env bash
echo "gh $*" >> "$FAKE_LOG"
if [ "$1 $2" = "issue list" ]; then
  case "$*" in
    *"--jq length"*) if [ -n "${FAKE_OPEN:-}" ]; then echo 1; else echo 0; fi ;;
    *) printf '%s' "${FAKE_OPEN:-}" ;;
  esac
  exit 0
fi
if [ "$1 $2" = "issue create" ]; then
  while [ $# -gt 0 ]; do
    if [ "$1" = "--body-file" ]; then cp "$2" "$FAKE_BODY"; fi
    shift
  done
fi
exit 0
"""
FAKE_DATE = '#!/usr/bin/env bash\necho "date $*" >> "$FAKE_LOG"\necho "${FAKE_LIMIT:?}"\n'
# The form the first draft used: mikefarah's yq reads an unquoted 2027-01-23 as a timestamp, and adding a string to a
# timestamp fails ("unable to parse duration"), so every scheduled run would have gone red.
YQ_EXPRESSION = """'.vulnerabilities[] | "\\(.expired_at) \\(.id)"'"""
OLD_YQ_EXPRESSION = """'.vulnerabilities[] | .expired_at + " " + .id'"""


def is_mikefarah_yq() -> bool:
    found = shutil.which("yq")
    if found is None:
        return False
    try:
        version = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except OSError:
        return False
    return "mikefarah" in version.stdout + version.stderr


needs_tools = pytest.mark.skipif(
    shutil.which("bash") is None or not is_mikefarah_yq(),
    reason="bash and mikefarah's yq (both on GitHub's Ubuntu runners) are needed",
)


def register(*entries: tuple[str, str]) -> str:
    lines = ["vulnerabilities:"]
    for vuln, when in entries:
        lines += [f"  - id: {vuln}", "    statement: >-", "      A made-up reason.", "    owner: hcw-sample-owner"]
        lines.append(f"    expired_at: {when}")
    return "\n".join(lines) + "\n"


def run_step(tmp_path: Path, register_text: str | None, limit: str = "2027-01-01", open_issue: str = "", script=None):
    work, tools = tmp_path / "work", tmp_path / "tools"
    work.mkdir()
    tools.mkdir()
    if register_text is not None:
        (work / ".trivyignore.yaml").write_text(register_text, encoding="utf-8")
    for name, text in (("gh", FAKE_GH), ("date", FAKE_DATE)):
        (tools / name).write_text(text, encoding="utf-8")
        (tools / name).chmod(0o755)
    (tmp_path / "step.sh").write_text(script or run_blocks(workflow())[0], encoding="utf-8")
    log, body = tmp_path / "calls.log", tmp_path / "body.md"
    env = {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "FAKE_LOG": str(log),
        "FAKE_BODY": str(body),
        "FAKE_LIMIT": limit,
        "FAKE_OPEN": open_issue,
        "GH_TOKEN": "not-a-real-token",
        "GH_REPO": "saulpatinojr/HCW-CloudCrawler_App",
    }
    result = subprocess.run(
        ["bash", str(tmp_path / "step.sh")], cwd=work, env=env, capture_output=True, text=True, timeout=60
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls, body.read_text(encoding="utf-8") if body.exists() else ""


def creates(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("gh issue create")]


@needs_tools
def test_the_real_register_runs_and_nothing_is_due_well_before_its_dates(tmp_path):
    result, calls, _ = run_step(tmp_path, REGISTER.read_text(encoding="utf-8"), limit="2026-01-01")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "No entry is due by 2026-01-01" in result.stdout and calls == ["date -u -d +14 days +%F"]


@needs_tools
def test_the_real_register_opens_one_issue_once_its_dates_are_near(tmp_path):
    result, calls, body = run_step(tmp_path, REGISTER.read_text(encoding="utf-8"), limit="2099-01-01")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(creates(calls)) == 1 and "CVE-2026-146838" in body


@needs_tools
def test_nothing_due_opens_no_issue(tmp_path):
    result, calls, _ = run_step(tmp_path, register(("CVE-2026-0001", "2027-02-01")), limit="2027-01-31")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "The earliest review date is 2027-02-01." in result.stdout
    assert not [c for c in calls if c.startswith("gh ")]


@needs_tools
def test_one_entry_due_opens_exactly_one_issue_that_says_what_to_do(tmp_path):
    text = register(("CVE-2026-0001", "2027-03-01"), ("CVE-2026-0002", "2027-01-10"), ("CVE-2026-0003", "2027-01-01"))
    result, calls, body = run_step(tmp_path, text, limit="2027-01-10")
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(c.startswith(f"gh label create {LABEL} --color D93F0B") and "--force" in c for c in calls)
    made = creates(calls)
    assert len(made) == 1
    assert "--title Image scan register: entries due for review by 2027-01-01" in made[0]
    assert f"--label {LABEL}" in made[0]
    assert "- `CVE-2026-0002`, review date 2027-01-10" in body, "an entry due on the last day of the window is due"
    assert "- `CVE-2026-0003`, review date 2027-01-01" in body
    assert "CVE-2026-0001" not in body
    assert "https://github.com/saulpatinojr/HCW-CloudCrawler_App/blob/main/.trivyignore.yaml" in body
    assert "at most 180 days" in body and "Never move a date only to make a run green" in body
    assert (
        "Close this issue in the pull request that removes the entries or moves their dates; while it stays open, "
        "the next reminder is not opened." in body
    )
    assert body.rstrip().endswith("---\n_Opened by the weekly register-expiry workflow._")
    assert not re.search(r"(?m)^ ", body), "the body keeps no indentation from the workflow file"


@needs_tools
def test_an_entry_already_past_its_date_is_due(tmp_path):
    result, calls, body = run_step(tmp_path, register(("CVE-2026-0004", "2026-11-01")), limit="2027-01-01")
    assert result.returncode == 0 and len(creates(calls)) == 1 and "CVE-2026-0004" in body


@needs_tools
def test_an_open_issue_means_no_second_one(tmp_path):
    result, calls, _ = run_step(tmp_path, register(("CVE-2026-0001", "2026-12-20")), open_issue="42")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "#42" in result.stdout and creates(calls) == []
    assert any(c.startswith(f"gh issue list --label {LABEL} --state open") for c in calls)


@needs_tools
@pytest.mark.parametrize(
    ("text", "words"),
    [
        (None, ".trivyignore.yaml is missing"),
        ("vulnerabilities: []\n", "lists no entries"),
        ("vulnerabilities:\n  - id: [unclosed\n", "yq could not read"),
        ("# nothing here\n", "lists no entries"),
        (register(("CVE-2026-0001", "next month")), "no readable expired_at date"),
        ("vulnerabilities:\n  - expired_at: 2027-01-01\n", "no readable expired_at date"),
        ("vulnerabilities:\n  - id: CVE-2026-0001\n", "no readable expired_at date"),
        (register(("not-an-advisory", "2027-01-01")), "or id (CVE- or GHSA-)"),
        (register(('"CVE-2026-0001 and more"', "2027-01-01")), "or id (CVE- or GHSA-)"),
        (register(('"[link](https://example.com)"', "2027-01-01")), "or id (CVE- or GHSA-)"),
    ],
)
def test_a_register_it_cannot_use_fails_the_run(tmp_path, text, words):
    result, calls, _ = run_step(tmp_path, text)
    assert result.returncode != 0
    assert words in result.stdout + result.stderr and creates(calls) == []


@needs_tools
@pytest.mark.parametrize(
    ("old", "new", "scenario"),
    [
        ('if [ "$open" != "0" ]; then', "if false; then", "open"),
        ('if [[ ! "$day" > "$limit" ]]; then due+=', 'if [[ "$day" < "$limit" ]]; then due+=', "edge"),
        ('if [ -z "$entries" ]; then', "if false; then", "empty"),
    ],
)
def test_the_run_tests_bite(tmp_path, old, new, scenario):
    """Each change below breaks one promise; the matching run must notice."""
    script = run_blocks(workflow())[0]
    assert old in script, f"the mutation no longer applies: {old!r}"
    broken = script.replace(old, new, 1)
    if scenario == "open":
        _, calls, _ = run_step(tmp_path, register(("CVE-2026-0001", "2026-12-20")), open_issue="42", script=broken)
        assert len(creates(calls)) == 1, "without the check a second issue would be opened"
    elif scenario == "edge":
        _, calls, _ = run_step(tmp_path, register(("CVE-2026-0002", "2027-01-10")), limit="2027-01-10", script=broken)
        assert creates(calls) == [], "an entry due on the last day of the window would be missed"
    else:
        result, _, _ = run_step(tmp_path, "vulnerabilities: []\n", script=broken)
        assert "lists no entries" not in result.stdout, "without the check the run would not say the register is empty"


@needs_tools
def test_a_ghsa_id_and_a_quoted_date_are_read(tmp_path):
    result, calls, body = run_step(tmp_path, register(("GHSA-abcd-1234-wxyz", '"2026-12-31"')), limit="2027-01-01")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(creates(calls)) == 1 and "- `GHSA-abcd-1234-wxyz`, review date 2026-12-31" in body


@needs_tools
def test_the_old_expression_fails_with_the_real_yq(tmp_path):
    """Proves the run tests use the real yq: the `+` form of the first draft fails on the real register."""
    script = run_blocks(workflow())[0]
    assert f"yq -r {YQ_EXPRESSION}" in script, "the step reads the register with string interpolation"
    broken = script.replace(YQ_EXPRESSION, OLD_YQ_EXPRESSION, 1)
    result, calls, _ = run_step(tmp_path, REGISTER.read_text(encoding="utf-8"), limit="2026-01-01", script=broken)
    assert result.returncode != 0 and "yq could not read" in result.stdout + result.stderr
    assert creates(calls) == []
