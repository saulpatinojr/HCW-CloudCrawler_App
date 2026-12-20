"""scripts/check-docs-governance.py: no docs/ folder, Markdown only where CLAUDE.md allows it, links that resolve.

The guides and decision records moved to the HCW documentation site on 2026-12-20 (owner decision; CLAUDE.md
"Documentation model"). This test runs the gate on the repository itself, so the `test` job enforces it, and proves on
a small made-up tree that it fails for each thing it is meant to catch.
"""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-docs-governance.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)


def _tree(tmp_path: Path) -> Path:
    tree = tmp_path / "repo"
    (tree / "infrastructure").mkdir(parents=True)
    (tree / "README.md").write_text("# x\n[changes](CHANGELOG.md) [infra](infrastructure/README.md)\n", "utf-8")
    changelog = "# changes\n[site](https://docs.hybridcloudworks.com/) [top](#changes)\n"
    (tree / "CHANGELOG.md").write_text(changelog, "utf-8")
    (tree / "infrastructure" / "README.md").write_text("[up](../README.md)\n", "utf-8")
    return tree


def test_the_repository_itself_passes():
    result = _run()
    assert result.returncode == 0, result.stderr
    assert not (ROOT / "docs").exists(), "this repository has no docs/ folder"


def test_a_clean_tree_passes(tmp_path):
    result = _run("--root", str(_tree(tmp_path)))
    assert result.returncode == 0, result.stderr


def test_any_file_under_docs_is_refused_and_the_message_names_the_site(tmp_path):
    tree = _tree(tmp_path)
    site = runpy.run_path(str(SCRIPT))["DOCS_SITE"]
    for stray in ("docs/configuration.md", "docs/adr/0009-new.md", "docs/data.json"):
        path = tree / stray
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
        bad = _run("--root", str(tree))
        assert bad.returncode == 1 and stray in bad.stderr, stray
        assert site in bad.stderr and "wiki" not in bad.stderr.lower()
        path.unlink()


def test_markdown_outside_the_allowed_list_is_refused(tmp_path):
    tree = _tree(tmp_path)
    for stray in ("guide.md", "src/notes.md", ".github/docs/runbook.md", "infrastructure/terraform/README.md"):
        path = tree / stray
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# stray\n", encoding="utf-8")
        bad = _run("--root", str(tree))
        assert bad.returncode == 1 and stray in bad.stderr, stray
        path.unlink()
    (tree / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True, exist_ok=True)
    (tree / ".github" / "ISSUE_TEMPLATE" / "task.md").write_text("# form\n", encoding="utf-8")
    assert _run("--root", str(tree)).returncode == 0


def test_a_relative_link_to_a_missing_file_is_refused(tmp_path):
    tree = _tree(tmp_path)
    (tree / "README.md").write_text("[moved](docs/configuration.md#settings)\n", encoding="utf-8")
    bad = _run("--root", str(tree))
    assert bad.returncode == 1 and "docs/configuration.md" in bad.stderr
    (tree / "README.md").write_text("# x\n", encoding="utf-8")
    (tree / "infrastructure" / "README.md").write_text("[gone](../nope.md)\n", encoding="utf-8")
    bad = _run("--root", str(tree))
    assert bad.returncode == 1 and "nope.md" in bad.stderr
