"""cleanup.ps1, run for real in PowerShell 7 against stand-ins for terraform, az and Microsoft Graph.

The stand-ins are PowerShell functions, which win over programs of the same name, so nothing here can reach Azure. The
script must never report success for something it did not see gone: not after a run that stopped part-way, and not on an
early "not found" from Entra."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / "infrastructure" / "terraform" / "appliance-azure" / "cleanup.ps1"
).read_text(encoding="utf-8")
SUB = "00000000-0000-0000-0000-000000000001"
TENANT = "00000000-0000-0000-0000-000000000002"
GROUP = f"/subscriptions/{SUB}/resourceGroups/hcw-sample-rg"

pytestmark = pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell 7 is not installed")

STAND_INS = r"""
function Start-Sleep { }
function terraform {
    $global:LASTEXITCODE = 0
    Add-Content calls.txt "terraform $args"
    if ($args[0] -eq 'show') { Get-Content state.json -Raw }
    if ($args[0] -eq 'apply') {
        Copy-Item after.json state.json -Force
        $global:LASTEXITCODE = [int]$env:T_APPLY_EXIT
    }
}
function az {
    $global:LASTEXITCODE = 0
    Add-Content calls.txt "az $args"
    if ($args[1] -eq 'show') { $env:T_TENANT }
    elseif ($args[1] -eq 'get-access-token') {
        if ($env:T_TOKEN_FAILS) { $global:LASTEXITCODE = 1 } else { 'stand-in' }
    }
    elseif ($args[0] -eq 'group') { $env:T_GROUP_EXISTS }
    elseif ($args[0] -eq 'role') {
        if ($env:T_ROLE_ERROR) { $global:LASTEXITCODE = 1; $env:T_ROLE_ERROR } else { $env:T_ROLES }
    }
}
$global:round = @{}
function Invoke-WebRequest {
    param($Method, $Uri, $Headers, [switch]$SkipHttpErrorCheck)
    $id = $Uri.Split('/')[-1]
    Add-Content calls.txt "graph $Method $Uri"
    if ($env:T_GRAPH -eq 'offline') { throw 'no network' }
    if ($env:T_GRAPH -eq 'forbidden') { return @{ StatusCode = $(if ($Method -eq 'DELETE') { 403 } else { 200 }) } }
    if ($Method -eq 'DELETE') {
        $global:round[$id]++
        # 'late': the item reaches the recycle bin only on the third look. 'absent': it never does.
        $code = if ($env:T_GRAPH -eq 'late' -and $global:round[$id] -eq 3) { 204 } else { 404 }
        if ($code -eq 204) { Add-Content purged.txt $id }
        return @{ StatusCode = $code }
    }
    return @{ StatusCode = 404 }
}
"""


def resource(kind: str, label: str, /, **values) -> dict:
    return {"mode": "managed", "type": kind, "name": label, "values": values}


APP = resource("azuread_application", "sign_in", object_id="app-1", display_name="hcw-sample-api")
PRINCIPAL = resource("azuread_service_principal", "sign_in", object_id="sp-1", display_name="hcw-sample-api")
RG = resource("azurerm_resource_group", "this", id=GROUP, name="hcw-sample-rg")
ROLE = resource("azurerm_role_assignment", "reader", id=f"{GROUP}/role-1", name="role-1", scope=f"/subscriptions/{SUB}")


class Folder:
    def __init__(self, path: Path):
        self.path = path
        (path / "cleanup.ps1").write_text(SCRIPT, encoding="utf-8")
        (path / "stand-ins.ps1").write_text(STAND_INS, encoding="utf-8")
        self.state("state.json", RG, ROLE, APP, PRINCIPAL)
        self.state("after.json")

    def state(self, name: str, *resources: dict) -> None:
        outputs = {"appliance_settings": {"value": {"CC_ENTRA_TENANT_ID": TENANT, "CC_ENTRA_AUDIENCE": "api://sample"}}}
        values = {"outputs": outputs, "root_module": {"resources": list(resources)}} if resources else None
        (self.path / name).write_text(json.dumps({"values": values} if values else {}), encoding="utf-8")

    def run(self, args: str = "-Yes", **env: str) -> subprocess.CompletedProcess:
        base = {"T_TENANT": TENANT, "T_GROUP_EXISTS": "false", "T_GRAPH": "late", "T_ROLES": "0", "T_APPLY_EXIT": "0"}
        command = f". ./stand-ins.ps1; & ./cleanup.ps1 {args}; exit $LASTEXITCODE"
        return subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=self.path,
            env={**os.environ, **base, **env},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )

    def lines(self, name: str) -> list[str]:
        file = self.path / name
        return file.read_text(encoding="utf-8").split("\n")[:-1] if file.exists() else []

    @property
    def pending(self) -> bool:
        return (self.path / "cleanup-pending.json").exists()


@pytest.fixture
def folder(tmp_path):
    return Folder(tmp_path)


def test_an_item_that_reaches_the_recycle_bin_late_is_still_emptied_out(folder):
    done = folder.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "All 4 items are gone" in done.stdout
    assert sorted(line.strip() for line in folder.lines("purged.txt")) == ["app-1", "sp-1"]
    assert not folder.pending


def test_a_preview_changes_nothing(folder):
    done = folder.run("-Preview")
    assert done.returncode == 0 and "nothing was removed" in done.stdout, done.stderr
    assert not [c for c in folder.lines("calls.txt") if "terraform apply" in c or "DELETE" in c]
    assert not folder.pending


def test_nothing_recorded_is_nothing_to_remove(folder):
    folder.state("state.json")
    done = folder.run()
    assert done.returncode == 0 and "nothing to remove" in done.stdout


def test_after_a_stop_part_way_the_next_run_still_empties_out_what_was_already_deleted(folder):
    folder.state("after.json", RG)
    first = folder.run(T_APPLY_EXIT="1")
    assert first.returncode != 0 and folder.pending and not folder.lines("purged.txt")

    folder.state("after.json")
    second = folder.run()
    assert second.returncode == 0, second.stdout + second.stderr
    assert "Not included" not in second.stdout, (
        "the registration was Terraform's own, although it is gone from the record"
    )
    assert sorted(line.strip() for line in folder.lines("purged.txt")) == ["app-1", "sp-1"]
    assert not folder.pending


@pytest.mark.parametrize("problem", [{"T_TOKEN_FAILS": "1"}, {"T_GRAPH": "offline"}, {"T_GRAPH": "forbidden"}])
def test_an_unfinished_check_is_a_failure_and_the_next_run_finishes_it(folder, problem):
    first = folder.run(**problem)
    assert first.returncode != 0 and "are gone" not in first.stdout and folder.pending

    applies = sum("terraform apply" in c for c in folder.lines("calls.txt"))
    second = folder.run()
    assert second.returncode == 0 and "earlier run left is gone" in second.stdout, second.stdout + second.stderr
    assert sum("terraform apply" in c for c in folder.lines("calls.txt")) == applies, "there was nothing left to apply"
    assert len(folder.lines("purged.txt")) == 2 and not folder.pending


def test_not_found_counts_only_after_a_full_minute_of_it(folder):
    done = folder.run(T_GRAPH="absent")
    assert done.returncode == 0, done.stdout + done.stderr
    assert sum(c.strip().endswith("deletedItems/app-1") and "DELETE" in c for c in folder.lines("calls.txt")) == 13


def test_a_group_that_is_still_there_is_reported(folder):
    done = folder.run(T_GROUP_EXISTS="true")
    assert done.returncode == 1 and "resource group hcw-sample-rg" in done.stdout and folder.pending


@pytest.mark.parametrize(
    "answer, code",
    [
        ({"T_ROLES": "1"}, 1),
        ({"T_ROLE_ERROR": "Forbidden"}, 1),
        ({"T_ROLE_ERROR": "ScopeNotFound"}, 0),
        ({"T_ROLE_ERROR": "ResourceNotFound"}, 0),
    ],
)
def test_a_role_counts_as_gone_only_when_azure_says_so(folder, answer, code):
    done = folder.run(**answer)
    assert done.returncode == code, done.stdout + done.stderr
    assert folder.pending is bool(code)


def test_a_note_about_another_subscription_stops_and_says_what_to_do(folder):
    note = {"subscription": "00000000-0000-0000-0000-000000000009", "tenant": TENANT, "items": []}
    (folder.path / "cleanup-pending.json").write_text(json.dumps(note), encoding="utf-8")
    done = folder.run()
    assert done.returncode != 0 and "Deleted applications" in " ".join((done.stdout + done.stderr).split())
    assert not [c for c in folder.lines("calls.txt") if "terraform apply" in c]


def test_another_directory_or_an_unreadable_note_stops_before_anything_is_removed(folder):
    assert folder.run(T_TENANT="00000000-0000-0000-0000-000000000003").returncode != 0
    (folder.path / "cleanup-pending.json").write_text("{", encoding="utf-8")
    assert folder.run().returncode != 0
    assert not [c for c in folder.lines("calls.txt") if "terraform apply" in c or "DELETE" in c]


def test_a_sign_in_registration_made_by_hand_is_named_as_not_included(folder):
    folder.state("state.json", RG, ROLE)
    done = folder.run()
    assert done.returncode == 0 and "Not included: the sign-in app registration (api://sample)" in done.stdout


def test_it_says_that_the_kept_records_go_too(folder):
    folder.state(
        "state.json", RG, resource("azurerm_storage_account", "records", id=f"{GROUP}/x", name="hcwsamplest01")
    )
    done = folder.run("-Preview")
    assert "Included: the appliance's kept records" in done.stdout, done.stdout + done.stderr
    folder.state("state.json", RG)
    assert "kept records" not in folder.run("-Preview").stdout
