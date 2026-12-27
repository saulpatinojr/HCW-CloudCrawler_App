#requires -Version 7
<#
.SYNOPSIS
Removes everything this folder deployed, then checks that nothing is left.

.DESCRIPTION
Works only from Terraform's own record of what it created (terraform.tfstate in this folder), so it can never remove
something else. It removes the resource group and everything Terraform put in it (the kept records
included), the role assignments, and both app
registrations, and then empties those registrations out of the directory's recycle bin, where Entra would otherwise
keep them for 30 days. It ends by asking Azure and Entra whether each one is really gone.

It does not remove the published image on Docker Hub, the GitHub release, the files on this computer, or a sign-in app
registration you made yourself. If it stops part-way it leaves cleanup-pending.json here, and the next run finishes it.
If someone added another resource to the resource group by hand, Terraform refuses to delete the group and says so.

.PARAMETER Preview
Lists what would be removed and changes nothing.

.PARAMETER Yes
Does not ask for confirmation.

.EXAMPLE
./cleanup.ps1 -Preview

.EXAMPLE
./cleanup.ps1
#>
param([switch]$Preview, [switch]$Yes)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
Set-Location $PSScriptRoot

foreach ($tool in 'terraform', 'az') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool is not installed, or not on PATH." }
}

terraform init -input=false -lockfile=readonly | Out-Null
if ($LASTEXITCODE) { throw 'terraform init failed. Nothing was removed.' }
$shown = terraform show -json
if ($LASTEXITCODE) { throw 'Terraform could not read its state. Nothing was removed.' }
$state = $shown | ConvertFrom-Json
$created = @($state.values.root_module.resources | Where-Object mode -EQ 'managed')

# What an earlier run started to remove but could not confirm. Terraform forgets an item as soon as it is deleted, so
# without this note a second run would never look at it again.
$noteFile = Join-Path $PSScriptRoot 'cleanup-pending.json'
$noteHelp = 'It lists what an earlier run still had to check. Look in the Azure portal under App registrations, Deleted applications, for anything left; then move that file to another folder and run this script again. Nothing was removed.'
$note = $null
if (Test-Path $noteFile) {
    try { $note = Get-Content $noteFile -Raw | ConvertFrom-Json } catch { }
    if (-not $note.subscription -or -not $note.tenant) {
        throw "$noteFile cannot be read. $noteHelp"
    }
}
if ($created.Count -eq 0 -and -not $note) {
    Write-Host 'Terraform has no record of a deployment in this folder, so there is nothing to remove.'
    Write-Host 'If you deployed from another copy of the repository, run this script there: the record is its terraform.tfstate file.'
    exit 0
}

# Everything needed later is read now, because the record is empty once the removal is done.
$group = $created | Where-Object type -EQ 'azurerm_resource_group' | Select-Object -First 1
$anyAzureId = ($created | Where-Object { $_.values.id -match '^/subscriptions/' } | Select-Object -First 1).values.id
$subscription = if ($group) { $group.values.id.Split('/')[2] } elseif ($note) { $note.subscription } elseif ($anyAzureId) { $anyAzureId.Split('/')[2] } else { $env:ARM_SUBSCRIPTION_ID }
if (-not $subscription) { throw 'Set $env:ARM_SUBSCRIPTION_ID to the subscription of the deployment first. Nothing was removed.' }
$env:ARM_SUBSCRIPTION_ID = $subscription
$tenant = az account show --subscription $subscription --query tenantId -o tsv
if ($LASTEXITCODE -or -not $tenant) { throw 'Run "az login" first, with the account that made the deployment. Nothing was removed.' }
$settings = $state.values.outputs.appliance_settings.value
foreach ($expected in $settings.CC_ENTRA_TENANT_ID, $note.tenant) {
    if ($expected -and $expected -ne $tenant) { throw 'The deployment belongs to another directory than its subscription does now. Nothing was removed.' }
}
if ($note -and $note.subscription -ne $subscription) { throw "$noteFile is about another subscription. $noteHelp" }

# One list of what to confirm afterwards: this run's items, and those an earlier run left unconfirmed.
$toConfirm = [ordered]@{}
foreach ($item in $note.items) { $toConfirm[$item.key] = $item }
foreach ($item in $created) {
    $v = $item.values
    $entry = switch ($item.type) {
        'azurerm_resource_group' { @{ key = $v.id; kind = 'group'; name = $v.name } }
        'azurerm_role_assignment' { @{ key = $v.id; kind = 'role'; name = $v.name; scope = $v.scope } }
        'azuread_service_principal' { @{ key = $v.object_id; kind = 'servicePrincipals'; name = $v.display_name } }
        'azuread_application' { @{ key = $v.object_id; kind = 'applications'; name = $v.display_name } }
    }
    if ($entry) { $toConfirm[$entry.key] = [pscustomobject]$entry }
}

# Remembered in the note too: on a second run the registration may be gone from Terraform's record already.
$signInByHand = if ($note) { [bool]$note.signInByHand }
else { -not ($created | Where-Object { $_.type -eq 'azuread_application' -and $_.name -eq 'sign_in' }) }

$planFile = Join-Path $PSScriptRoot 'cleanup.tfplan'
try {
    if ($created.Count) {
        terraform plan -destroy -input=false -out $planFile | Out-Null
        if ($LASTEXITCODE) { throw 'Terraform could not plan the removal. Run "terraform plan -destroy" to see why. Nothing was removed.' }
        Write-Host "`nThis removes $($created.Count) items:`n"
        foreach ($item in $created) {
            $name = $item.values.display_name ?? $item.values.name ?? ''
            Write-Host "  $($item.type)  $name"
        }
    }
    if ($created | Where-Object type -EQ 'azurerm_storage_account') {
        Write-Host "`nIncluded: the appliance's kept records (decisions, answers, findings and evidence). Azure may let an administrator recover the deleted storage account for up to 14 days; do not count on it."
    }
    if ($note) {
        Write-Host "`nAn earlier run could not confirm these, so they are finished and checked again:`n"
        foreach ($item in $note.items) { Write-Host "  $($item.kind)  $($item.name)" }
    }
    if ($signInByHand) {
        Write-Host "`nNot included: the sign-in app registration ($($settings.CC_ENTRA_AUDIENCE)). It was made by hand, not by this deployment."
    }
    if ($created | Where-Object type -EQ 'azurerm_container_app_environment') {
        Write-Host "`nRemoving the Container Apps environment is slow on Azure's side: allow up to half an hour, and leave this window open."
    }
    if ($Preview) { Write-Host "`nPreview only: nothing was removed."; exit 0 }

    if (-not $Yes) {
        $word = if ($group) { $group.values.name } else { 'remove' }
        Write-Host "`nThis cannot be undone."
        if ((Read-Host "Type $word to go ahead") -cne $word) { Write-Host 'Stopped. Nothing was removed.'; exit 1 }
    }

    # Written before anything is deleted, in one step, so that a stop at any later point loses nothing.
    @{ subscription = $subscription; tenant = $tenant; signInByHand = $signInByHand; items = @($toConfirm.Values) } |
        ConvertTo-Json -Depth 5 | Set-Content "$noteFile.tmp"
    Move-Item "$noteFile.tmp" $noteFile -Force

    if ($created.Count) {
        terraform apply -input=false $planFile
        if ($LASTEXITCODE) { throw 'The removal stopped part-way. Read the error above, then run this script again: it continues from what is left.' }
    }
}
finally {
    Remove-Item $planFile -ErrorAction SilentlyContinue
}

function Get-GraphStatus([string]$Method, [string]$Path) {
    try {
        $answer = Invoke-WebRequest -Method $Method -Uri "https://graph.microsoft.com/v1.0/$Path" -Headers $script:headers -SkipHttpErrorCheck
        return [int]$answer.StatusCode
    }
    catch { return 0 }  # no answer at all (network): never read as "gone"
}

$left = @()
# Service principals first: emptying out an application can take its service principal with it.
$directoryObjects = @($toConfirm.Values | Where-Object kind -In 'servicePrincipals', 'applications' | Sort-Object kind -Descending)
if ($directoryObjects.Count) {
    $token = az account get-access-token --tenant $tenant --resource https://graph.microsoft.com --query accessToken -o tsv
    if ($LASTEXITCODE -or -not $token) { throw 'The Azure resources are removed, but Entra could not be checked. Run "az login", then run this script again: it finishes the rest.' }
    $script:headers = @{ Authorization = "Bearer $token" }
    $progress = @{}
    foreach ($item in $directoryObjects) { $progress[$item.key] = @{ purged = $false; absent = 0; gone = $false; answer = 0 } }
    # A deleted item can take a while to show up in the recycle bin, so one "not found" proves nothing. An item is gone
    # once Entra confirmed emptying it out and finds it nowhere, or found it nowhere for a full minute (13 checks).
    foreach ($try in 1..24) {
        foreach ($item in $directoryObjects) {
            $p = $progress[$item.key]
            if ($p.gone) { continue }
            $p.answer = Get-GraphStatus DELETE "directory/deletedItems/$($item.key)"
            if ($p.answer -eq 204) { $p.purged = $true }
            $absent = (Get-GraphStatus GET "directory/deletedItems/$($item.key)") -eq 404 -and (Get-GraphStatus GET "$($item.kind)/$($item.key)") -eq 404
            $p.absent = if ($absent -and $p.answer -in 204, 404) { $p.absent + 1 } else { 0 }
            $p.gone = $p.absent -ge 13 -or ($p.purged -and $p.absent -ge 1)
        }
        if (-not ($progress.Values | Where-Object { -not $_.gone })) { break }
        if ($try -eq 1) { Write-Host "`nEmptying the app registrations out of the recycle bin. This can take two minutes." }
        Start-Sleep -Seconds 5
    }
    foreach ($item in $directoryObjects) {
        $p = $progress[$item.key]
        if ($p.gone) { continue }
        $why = if ($p.answer -eq 403) { 'your account may not empty it out; that takes the Application Administrator role' } else { "last answer from Entra: $($p.answer)" }
        $left += "$($item.kind) $($item.name) ($why)"
    }
}
foreach ($item in $toConfirm.Values) {
    if ($item.kind -eq 'group') {
        $exists = az group exists --subscription $subscription --name $item.name
        if ($LASTEXITCODE -or $exists -ne 'false') { $left += "resource group $($item.name)" }
    }
    elseif ($item.kind -eq 'role') {
        # The role assignment's own id, looked for among the assignments that still exist on its scope.
        $found = az role assignment list --subscription $subscription --scope $item.scope --query "[?name=='$($item.name)'] | length(@)" -o tsv 2>&1
        # A scope that no longer exists has no assignments either. Any other error leaves it unconfirmed.
        if ($LASTEXITCODE -and "$found" -match 'ResourceGroupNotFound|ResourceNotFound|ScopeNotFound') { continue }
        if ($LASTEXITCODE -or "$found" -ne '0') { $left += "role assignment on $($item.scope) (answer: $found)" }
    }
}

if ($left.Count) {
    Write-Host "`nNot confirmed as removed:"
    $left | ForEach-Object { Write-Host "  $_" }
    Write-Host 'Run this script again to finish: it remembers these.'
    exit 1
}
Remove-Item $noteFile
if ($created.Count) { Write-Host "`nAll $($created.Count) items are gone. Azure and Entra were both asked." }
else { Write-Host "`nEverything the earlier run left is gone. Azure and Entra were both asked." }
# Said outright: otherwise the last az answer would decide the exit code.
exit 0
