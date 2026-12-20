#!/usr/bin/env python
"""Documentation governance gate (owner decision 2026-12-20; CLAUDE.md "Documentation model").

The long-form documentation of this repository (guides, runbooks, architecture and decision records) lives on the HCW
documentation site, https://docs.hybridcloudworks.com/apps/cloud-crawler/, written in the `docs/apps/cloud-crawler/`
folder of the website repository saulpatinojr/HCW-HybridCloudWorks. In the owner's words: "the wiki does not exist
anymore and /docs should not [be] documentation". So this repository has no `docs/` folder, and Markdown is allowed
only in the files listed in ALLOWED (and issue templates under .github/ISSUE_TEMPLATE/). Every relative link in those
files must point at a file or folder that exists, so nothing points at a page that has moved. Exits non-zero otherwise.

The pattern is the Cloud Assessor App's `scripts/check-docs-governance.py`; this repository's list is its own.

uv run python scripts/check-docs-governance.py            # validate (CI: tests/unit/test_docs_governance.py)
uv run python scripts/check-docs-governance.py --root DIR # validate another tree (tests)
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

DOCS_SITE = "https://docs.hybridcloudworks.com/apps/cloud-crawler/"
ALLOWED = (
    # the repository's front page, its record of changes and its record of what was checked
    "README.md",
    "CHANGELOG.md",
    "VALIDATION.md",
    # community files GitHub reads from the root
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    # the working agreement for AI coding agents
    "CLAUDE.md",
    # files GitHub itself reads from .github/
    ".github/SECURITY.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/copilot-instructions.md",
    # short folder READMEs that say what the folder holds, next to the files they describe
    "infrastructure/README.md",
    "samples/README.md",
    # package metadata the engine wheel build requires (`readme = "README.md"`)
    "packages/cloud-crawler-core/README.md",
)
ALLOWED_PREFIXES = (".github/ISSUE_TEMPLATE/",)
MARKDOWN = {".md", ".markdown", ".mdx", ".rst"}
SKIP_PARTS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}
LINK = re.compile(r"\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")


def files(root: Path) -> list[str]:
    """Tracked and untracked-but-not-ignored files; a plain walk where git is not available (tests)."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        listed = [line for line in out.splitlines() if line]
    except subprocess.CalledProcessError, FileNotFoundError:
        listed = [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]
    return [rel for rel in listed if not SKIP_PARTS.intersection(Path(rel).parts) and (root / rel).is_file()]


def is_markdown(rel: str) -> bool:
    path = Path(rel)
    return path.suffix.lower() in MARKDOWN or path.name.upper() == "README"


def check(root: Path) -> list[str]:
    problems: list[str] = []
    allowed_present: list[str] = []
    for rel in files(root):
        if rel.split("/", 1)[0] == "docs":
            problems.append(
                f"{rel}: this repository has no docs/ folder; documentation goes on the documentation site "
                f"({DOCS_SITE}), written in the website repository's docs/apps/cloud-crawler/ folder"
            )
            continue
        if not is_markdown(rel):
            continue
        if rel in ALLOWED or rel.startswith(ALLOWED_PREFIXES):
            allowed_present.append(rel)
            continue
        problems.append(
            f"{rel}: Markdown outside the allowed list; move it to the documentation site ({DOCS_SITE}), "
            "written in the website repository's docs/apps/cloud-crawler/ folder (see CLAUDE.md 'Documentation model')"
        )
    for rel in allowed_present:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = target.split("#", 1)[0]
            if not target:
                continue
            base = root if target.startswith("/") else path.parent
            if (base / target.lstrip("/")).exists():
                continue
            problems.append(f"{rel}: link target {target!r} does not exist")
    return problems


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    if "--root" in argv:
        root = Path(argv[argv.index("--root") + 1]).resolve()
    problems = check(root)
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)
    if not problems:
        print(
            f"docs governance: {len(ALLOWED)} allowed Markdown files, no stray Markdown, every relative link resolves"
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
