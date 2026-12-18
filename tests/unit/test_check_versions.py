"""scripts/check-versions.sh: versions.env and every FROM of the Dockerfile name the same base image and digest.

Runs the script against the real files, then against mutated copies, so a drifted digest, a drifted tag, a
PYTHON_VERSION that the tag does not carry and a versions.env without a digest each fail. The same script holds the
Azure MCP Server image of the hosted run (ADR 0008): the tests at the end mutate versions.env and the Terraform
variables file, so a Terraform default that drifts from the recorded pin fails too."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-versions.sh"
DOCKERFILE = ROOT / "infrastructure" / "docker" / "Dockerfile"
VERSIONS = ROOT / "infrastructure" / "docker" / "versions.env"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not on PATH")


def run(*args: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(SCRIPT), *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=60)


def pin() -> tuple[str, str]:
    values = dict(line.split("=", 1) for line in VERSIONS.read_text(encoding="utf-8").splitlines() if "=" in line)
    return values["PYTHON_IMAGE"], values["PYTHON_IMAGE_DIGEST"]


def test_the_real_files_agree():
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    image, digest = pin()
    froms = [line for line in DOCKERFILE.read_text(encoding="utf-8").splitlines() if line.startswith("FROM ")]
    assert result.stdout.count("ok FROM") == len(froms) >= 2
    assert f"{image}@{digest}" in result.stdout


def test_a_from_with_a_different_digest_fails(tmp_path):
    _, digest = pin()
    other = "sha256:" + "0" * 64
    assert digest != other
    text = DOCKERFILE.read_text(encoding="utf-8")
    first, rest = text.split(digest, 1)
    mutated = tmp_path / "Dockerfile"
    mutated.write_text(first + other + rest, encoding="utf-8")
    result = run(mutated, VERSIONS)
    assert result.returncode == 1
    assert "is neither an earlier stage nor" in result.stdout


def test_a_from_with_a_different_tag_fails(tmp_path):
    image, _ = pin()
    mutated = tmp_path / "Dockerfile"
    mutated.write_text(DOCKERFILE.read_text(encoding="utf-8").replace(image, "python:3.15.1-slim-trixie"), "utf-8")
    assert run(mutated, VERSIONS).returncode == 1


def test_a_from_that_names_an_earlier_stage_passes(tmp_path):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(f"FROM {image}@{digest} AS build\nFROM build AS final\n", encoding="utf-8")
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 0, result.stdout
    assert "(earlier stage)" in result.stdout


@pytest.mark.parametrize(
    "replace",
    [
        ("PYTHON_IMAGE_DIGEST=sha256:", "PYTHON_IMAGE_DIGEST=latest-"),  # not a digest
        ("PYTHON_VERSION=3.15.3", "PYTHON_VERSION=3.15.1"),  # the tag no longer carries the version
    ],
)
def test_a_broken_versions_env_fails(tmp_path, replace):
    text = VERSIONS.read_text(encoding="utf-8")
    assert replace[0] in text
    broken = tmp_path / "versions.env"
    broken.write_text(text.replace(replace[0], replace[1]), encoding="utf-8")
    assert run(DOCKERFILE, broken).returncode == 1


def test_a_digest_of_64_non_hex_characters_fails(tmp_path):
    _, digest = pin()
    broken = tmp_path / "versions.env"
    broken.write_text(VERSIONS.read_text(encoding="utf-8").replace(digest, "sha256:" + "g" * 64), encoding="utf-8")
    result = run(DOCKERFILE, broken)
    assert result.returncode == 1
    assert "64 lowercase hex" in result.stdout


@pytest.mark.parametrize(
    "line",
    ["from python:3.14-slim AS late", "  From python:3.14-slim", "\tFROM --platform=linux/amd64 python:3.14-slim"],
)
def test_an_unpinned_from_in_any_case_or_indent_fails(tmp_path, line):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(f"FROM {image}@{digest} AS build\n{line}\n", encoding="utf-8")
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 1, result.stdout
    assert "FROM python:3.14-slim is neither an earlier stage nor" in result.stdout


def test_a_platform_flag_before_the_pinned_image_passes(tmp_path):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(f"FROM --platform=$BUILDPLATFORM {image}@{digest} AS build\nfrom build\n", encoding="utf-8")
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 0, result.stdout
    assert result.stdout.count("ok FROM") == 2


def test_a_from_line_inside_a_heredoc_is_text_not_a_stage(tmp_path):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        f"FROM {image}@{digest} AS build\n"
        "RUN python - <<'PY'\n"
        'print("""\n'
        "FROM not-an-image\n"
        '""")\n'
        "PY\n"
        "RUN <<-EOF cat > /tmp/notes\n"
        "\tfrom also-not-an-image\n"
        "\tEOF\n"
        "FROM build\n",
        encoding="utf-8",
    )
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 0, result.stdout
    assert result.stdout.count("ok FROM") == 2


def test_a_from_after_a_heredoc_is_still_checked(tmp_path):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        f"FROM {image}@{digest} AS build\nRUN <<EOF\necho hi\nEOF\nFROM python:3.14-slim\n", encoding="utf-8"
    )
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 1
    assert "FROM python:3.14-slim is neither an earlier stage nor" in result.stdout


@pytest.mark.parametrize("command", ["RUN echo '<<EOF'", 'RUN echo "<<EOF"', "RUN echo hi # <<EOF", "RUN cat <<<EOF"])
def test_text_that_only_looks_like_a_heredoc_opens_none(tmp_path, command):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(f"FROM {image}@{digest} AS build\n{command}\nFROM python:3.14-slim\n", encoding="utf-8")
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 1, result.stdout
    assert "FROM python:3.14-slim is neither an earlier stage nor" in result.stdout


def test_a_heredoc_that_never_closes_fails(tmp_path):
    image, digest = pin()
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(f"FROM {image}@{digest} AS build\nRUN <<EOF\necho hi\nFROM python:3.14-slim\n", "utf-8")
    result = run(dockerfile, VERSIONS)
    assert result.returncode == 1
    assert "a heredoc never closes" in result.stdout


def test_a_dockerfile_without_from_fails(tmp_path):
    empty = tmp_path / "Dockerfile"
    empty.write_text("# no stages\n", encoding="utf-8")
    assert run(empty, VERSIONS).returncode == 1


def test_ci_and_make_lint_run_it():
    assert "bash scripts/check-versions.sh" in (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "bash scripts/check-versions.sh" in (ROOT / "Makefile").read_text(encoding="utf-8")


# The Azure MCP Server image (ADR 0008, decision 1.2): recorded in versions.env, deployed by the Terraform default.

TF_VARIABLES = ROOT / "infrastructure" / "terraform" / "appliance-azure" / "variables.tf"
MCP_DIGEST = "sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa"


def mcp_pin() -> tuple[str, str]:
    values = dict(
        line.split("=", 1)
        for line in VERSIONS.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    return values["AZURE_MCP_IMAGE"], values["AZURE_MCP_IMAGE_DIGEST"]


def test_versions_env_records_the_azure_mcp_image_at_the_pinned_version_and_digest():
    from cloud_crawler_appliance.mcp_host.contract import PIN

    image, digest = mcp_pin()
    assert image == f"mcr.microsoft.com/azure-sdk/azure-mcp:{PIN}", "ADR 0001: the container path and the 3.0.0 pin"
    assert digest == MCP_DIGEST, "the index digest ADR 0008 recorded from the registry (fact 13)"


def test_the_terraform_default_is_the_recorded_azure_mcp_image():
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    image, digest = mcp_pin()
    assert f"ok azure_mcp_image_ref default {image.rsplit(':', 1)[0]}@{digest}" in result.stdout


def test_a_terraform_default_with_another_digest_fails(tmp_path):
    _, digest = mcp_pin()
    mutated = tmp_path / "variables.tf"
    text = TF_VARIABLES.read_text(encoding="utf-8")
    assert text.count(digest) == 1, "the digest is written once in variables.tf, as the default"
    mutated.write_text(text.replace(digest, "sha256:" + "1" * 64), encoding="utf-8")
    result = run(DOCKERFILE, VERSIONS, mutated)
    assert result.returncode == 1
    assert "the default of azure_mcp_image_ref is" in result.stdout and "change the two together" in result.stdout


def test_a_terraform_default_that_names_a_tag_fails(tmp_path):
    _, digest = mcp_pin()
    mutated = tmp_path / "variables.tf"
    mutated.write_text(TF_VARIABLES.read_text(encoding="utf-8").replace(f"@{digest}", ":3.0.0"), encoding="utf-8")
    assert run(DOCKERFILE, VERSIONS, mutated).returncode == 1


def test_a_default_on_another_variable_does_not_satisfy_the_check(tmp_path):
    image, digest = mcp_pin()
    mutated = tmp_path / "variables.tf"
    mutated.write_text(
        'variable "other" {\n  default = "' + image.rsplit(":", 1)[0] + "@" + digest + '"\n}\n'
        'variable "azure_mcp_image_ref" {\n  type = string\n}\n',
        encoding="utf-8",
    )
    result = run(DOCKERFILE, VERSIONS, mutated)
    assert result.returncode == 1 and "the default of azure_mcp_image_ref is ''" in result.stdout


def test_a_missing_terraform_variables_file_fails(tmp_path):
    result = run(DOCKERFILE, VERSIONS, tmp_path / "absent.tf")
    assert result.returncode == 1 and "the Terraform variables file is missing" in result.stdout


@pytest.mark.parametrize(
    ("line", "replacement", "words"),
    [
        ("AZURE_MCP_IMAGE_DIGEST=", "AZURE_MCP_IMAGE_DIGEST=sha256:abc", "AZURE_MCP_IMAGE_DIGEST must appear once"),
        (
            "AZURE_MCP_IMAGE=",
            "AZURE_MCP_IMAGE=mcr.microsoft.com/azure-sdk/azure-mcp:latest",
            "AZURE_MCP_IMAGE must appear",
        ),
        ("AZURE_MCP_IMAGE=", "", "AZURE_MCP_IMAGE must appear"),
    ],
)
def test_a_versions_env_without_a_well_formed_azure_mcp_pin_fails(tmp_path, line, replacement, words):
    mutated = tmp_path / "versions.env"
    lines = VERSIONS.read_text(encoding="utf-8").splitlines()
    mutated.write_text(
        "\n".join(replacement if candidate.startswith(line) else candidate for candidate in lines) + "\n",
        encoding="utf-8",
    )
    result = run(DOCKERFILE, mutated, TF_VARIABLES)
    assert result.returncode == 1 and words in result.stdout


def test_a_moved_azure_mcp_digest_in_versions_env_alone_fails(tmp_path):
    _, digest = mcp_pin()
    mutated = tmp_path / "versions.env"
    mutated.write_text(VERSIONS.read_text(encoding="utf-8").replace(digest, "sha256:" + "2" * 64), encoding="utf-8")
    result = run(DOCKERFILE, mutated, TF_VARIABLES)
    assert result.returncode == 1 and "change the two together" in result.stdout
