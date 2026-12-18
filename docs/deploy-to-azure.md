# Deploy to Azure

How the owner puts Cloud Crawler on Azure Container Apps (Azure's service for running containers without managing
servers), next to its own copy of Microsoft's Azure MCP Server 3.0.0. The design is
[decision record 0008](adr/0008-hosted-run-on-container-apps-with-azure-mcp-over-http.md).

> **This has never been done.** The deployment code passes Terraform's own checks and fifteen tests that plan
> against stand-ins for Azure. Nothing was ever applied, no image has been published, and no call to Azure was made.
> The first run of this page is the first real test of all of it, so read each result before going on, and expect
> to stop and ask.
>
> **Only the owner applies.** No automated session and no workflow runs `terraform apply`. Not for production: the
> program still reports `"production": false`.

## What gets created

Terraform is a tool that reads files describing cloud resources and creates them. The files are in
`infrastructure/terraform/appliance-azure/`. With one subscription to read, they create twelve things:

| What | Why |
| --- | --- |
| A resource group and a Log Analytics workspace | A folder for everything below, and somewhere for the containers' logs (kept 30 days). |
| One Container Apps environment | The private space the two containers share. It holds these two and nothing else. |
| The container app `ca-cc-azmcp-…` | Microsoft's Azure MCP Server 3.0.0 image, unchanged, pinned by its checksum. It reads Azure. |
| The container app `ca-cc-appliance-…` | This repository's image, by its checksum. It asks the first one for readings. |
| Two managed identities | A managed identity is an identity Azure gives to a running resource, with no password or key. One per container. |
| One role assignment per subscription you list | The built-in **Reader** role for the Azure MCP identity: it can read how resources are configured, and nothing else. The appliance's identity gets no Azure role at all. |
| One app registration, its service principal, its address and one role assignment in your directory | How the appliance proves to the Azure MCP container who it is. It has one application role, given to the appliance's identity only, and **no password and no certificate**. |

Neither container can be reached from outside the environment. No secret is created or stored anywhere; the file
Terraform keeps about what it created (its state) holds identifiers only.

Both containers run one copy each, all the time, so they cost money while they exist. This page puts no amount on
that.

**Azure MCP Server sends usage information to Microsoft by default.** The owner decided on 2026-12-18 to leave that
on. To turn it off, add the line `azure_mcp_telemetry_enabled = false` to the file you make in step 5.

## Before you start

- **A published image.** Do "Releasing the image" in the [repository README](../README.md#releasing-the-image) and
  release a version. You need the line the release run prints under "Published image"; it starts
  `docker.io/hybridcloudworks/img-cc-appliance-app@sha256:`.
- **The appliance's own sign-in registration.** Do "What you do in Microsoft Entra, once" in the
  [repository README](../README.md#what-you-do-in-microsoft-entra-once). You need its Application ID URI (it starts
  `api://`). This is a different registration from the one this page creates.
- **Tools on your computer:** [Terraform](https://developer.hashicorp.com/terraform/install) 1.11 or later, the
  [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli-windows), and git. The commands are for
  PowerShell 7.
- **Rights on your own account, in Azure.** On the subscription the resources go in you need to create resources
  and to assign roles: **Owner**, or **Contributor** together with **User Access Administrator**. On each other
  subscription the appliance may read you need only the right to assign roles: **Owner** or **User Access
  Administrator** ([Azure built-in roles](https://learn.microsoft.com/azure/role-based-access-control/built-in-roles)).
- **Rights on your own account, in the directory (Microsoft Entra).** The deployment creates an app registration and
  gives its application role to a managed identity. Two Microsoft pages say which directory roles can do that.
  Creating a registration needs at least **Application Developer** where the directory does not let every user
  register applications
  ([Least privileged roles by task](https://learn.microsoft.com/entra/identity/role-based-access-control/delegate-by-task)).
  Granting an application role to a service principal (a managed identity is one) is supported for **Cloud
  Application Administrator** and **Application Administrator**, among others
  ([Grant an appRoleAssignment to a service principal](https://learn.microsoft.com/graph/api/serviceprincipal-post-approleassignments?view=graph-rest-1.0#permissions)).
  So **Cloud Application Administrator** covers both. **Not verified:** this was read from those pages on
  2026-12-18 and never tried, and whether a smaller role is enough for the grant (for example being the owner of
  the registration the deployment has just created) was not checked. If step 8 stops at the role assignment with an
  "insufficient privileges" message, this is the cause.

## Steps

1. **Get the current code.** In PowerShell, from your clone of the repository:

    ```powershell
    git switch main; git pull origin main
    ```

    You should see `Already up to date.` or a list of updated files.

2. **Go to the deployment folder.**

    ```powershell
    Set-Location infrastructure/terraform/appliance-azure
    ```

    You should see the prompt end in `appliance-azure`.

3. **Sign in to Azure.**

    ```powershell
    az login
    ```

    A browser opens. You should see, back in the window, a list of your subscriptions. If the directory shown is not
    the one you mean, close the list and run `az login` again, choosing the right account.

4. **Say which subscription the resources are created in.** The line asks for its id, so nothing is typed into a
   file. It is an identifier, not a secret.

    ```powershell
    $env:ARM_SUBSCRIPTION_ID = Read-Host "Subscription id to create the resources in"
    ```

    You should be asked once and see nothing else. The setting lasts until you close the window; if you come back
    later, run this step again.

5. **Write your values into `terraform.tfvars`.** That file name is ignored by git, so your ids are never
   committed. The line asks six questions and writes the file. PowerShell only (the backticks are PowerShell's way
   of writing a quotation mark inside text):

    ```powershell
    $image = Read-Host "The image line from the release run (docker.io/hybridcloudworks/img-cc-appliance-app@sha256:...)"; $tenant = Read-Host "Directory (tenant) ID"; $sub = Read-Host "Id of the subscription the appliance may read"; $aud = Read-Host "Application ID URI of the appliance's own sign-in registration (api://...)"; $loc = Read-Host "Azure region name, as az account list-locations shows it in the Name column"; $short = Read-Host "Short code for that region in resource names (2 to 6 lower-case letters)"; @("image_ref = `"$image`"", "tenant_id = `"$tenant`"", "reader_scopes = [`"/subscriptions/$sub`"]", "appliance_auth_audience = `"$aud`"", "location = `"$loc`"", "location_short = `"$short`"") | Set-Content -Encoding ascii terraform.tfvars
    ```

    You should see six questions and then nothing. Check the file with `Get-Content terraform.tfvars`: six lines, each
    a name, an equals sign and your value in quotation marks. To let the appliance read more than one subscription,
    open the file and add entries to `reader_scopes`, separated by commas, each in the form
    `"/subscriptions/` and the id and `"`. `terraform.tfvars.example` in the same folder shows the shape.

6. **Download what Terraform needs.** This fetches the two providers (the programs Terraform uses to talk to Azure
   and to your directory), at the versions the repository locked.

    ```powershell
    terraform init -input=false
    ```

    You should see `Terraform has been successfully initialized!`. Terraform will keep its record of what it created
    in a file named `terraform.tfstate` in this folder. git ignores it. **Keep that file:** changing or removing the
    deployment later needs it. It holds identifiers, not secrets.

7. **Make the plan, and read it.** A plan is the list of what Terraform would do. It changes nothing.

    ```powershell
    terraform plan -input=false -out cc.tfplan
    ```

    You should see a long list ending in `Plan: 12 to add, 0 to change, 0 to destroy.` (one more for each extra
    subscription you listed). Before going on, check all of these in the list:

    - **Nothing is destroyed or changed.** The last line says `0 to change, 0 to destroy`. On a first run anything
      else is wrong.
    - **Two container apps**, `azurerm_container_app.appliance` and `azurerm_container_app.azure_mcp`, and each has
      `external_enabled = false`.
    - **The images are the ones you expect**: the appliance's `image` is the line you pasted, and the other is
      `mcr.microsoft.com/azure-sdk/azure-mcp@sha256:7928ff3246da45d07b241c66e4631dd409e60fe898e215c20af58b56730be2fa`.
    - **One kind of Azure role**: every `azurerm_role_assignment` says `role_definition_name = "Reader"`, and its
      `scope` is a subscription you listed.
    - **No password**: nothing in the list is named `password`, `secret` or `certificate`.

    If the command stops with an error that names one of your values (for example `image_ref must be ...`), the
    value has the wrong shape: fix that line in `terraform.tfvars` and run this step again. If anything in the list
    surprises you, stop here and ask. Nothing has been created yet.

8. **Apply the plan.** **This step creates resources that cost money, changes access on your subscriptions and
   creates an app registration in your directory.** It is undone by "Remove the deployment" below. Run it only when
   step 7 read as described.

    ```powershell
    terraform apply cc.tfplan
    ```

    You should see, after a few minutes, `Apply complete! Resources: 12 added, 0 changed, 0 destroyed.` and a list of
    outputs. If it stops with an error, read the last lines: what was created so far stays, and running steps 7 and 8
    again continues from there. An error that says you are not authorised means the rights under "Before you start"
    are missing on that subscription or in the directory.

9. **Check that both containers are running.** The two lines read the names from Terraform, so nothing is retyped.

    ```powershell
    $rg = terraform output -raw resource_group_name; $app = terraform output -raw appliance_app_name; az containerapp show --name $app --resource-group $rg -o json | ConvertFrom-Json | Select-Object -ExpandProperty properties | Select-Object runningStatus, latestRevisionName
    ```

    ```powershell
    $rg = terraform output -raw resource_group_name; $app = terraform output -raw azure_mcp_app_name; az containerapp show --name $app --resource-group $rg -o json | ConvertFrom-Json | Select-Object -ExpandProperty properties | Select-Object runningStatus, latestRevisionName
    ```

    You should see `Running` and a revision name for each. **These two lines were not run** when this page was
    written, because nothing was deployed; if a column comes back empty, look at the app in the
    [Azure portal](https://portal.azure.com/) under Container Apps instead. If a container keeps restarting, read
    its log:

    ```powershell
    $rg = terraform output -raw resource_group_name; $app = terraform output -raw azure_mcp_app_name; az containerapp logs show --name $app --resource-group $rg --tail 50
    ```

10. **Write down what you saw.** Add a section to `VALIDATION.md` in a pull request: the date, the image line, and
    what steps 8 and 9 printed. The first deployment is the evidence the decision record is waiting for.

## What this page cannot check yet

The decision record lists five things the first deployment has to show
([decision record 0008](adr/0008-hosted-run-on-container-apps-with-azure-mcp-over-http.md), "Validation"): the
Azure MCP container answers `200` on `/health`; a call to it without a token answers `401`; the appliance's
`/api/health` reports `azureConnectivity: http-managed-identity`; one collection run returns evidence read through
the managed identity; and the same run with Reader removed records error codes and writes no evidence.

Step 9 covers the first of these only indirectly (a container whose health check fails does not stay `Running`).
The others need a caller **inside** the environment, because by design nothing outside it can reach either
container, and the appliance has no screen. The exact commands for that were **not written**, because they could not
be tried without a deployment. Treat them as the next piece of work once the two containers are running, and do not
call the hosted connection proven until they are done.

Three more things were not verified and are most likely to show up at step 9:

- **The Azure MCP container may not honour its arguments.** Microsoft's own sample passes them the way this code
  does, but that was never observed on the 3.0.0 image. The fallback is in the decision record (decision 1.3).
- **The Azure MCP container may redirect its callers to HTTPS.** It listens on plain HTTP behind Azure's own
  encrypted front door, so none is expected. If its log or the appliance's errors show redirects (status `307`),
  add the line `azure_mcp_disable_https_redirection = true` to `terraform.tfvars`, run steps 7 and 8 again, and
  record it as an amendment to the decision record.
- **Docker Hub limits pulls made without signing in**, and Azure pulls the appliance image that way. One copy that
  rarely restarts makes a refusal unlikely, not impossible.

## Change or roll back

- **A new version of the image.** Change the `image_ref` line in `terraform.tfvars` to the new release's line, then
  run steps 7 and 8. The plan should say `1 to change`. The ledger lives in memory, so it is emptied.
- **Switch the hosted connection off without removing anything.** That is one setting on the appliance,
  `CC_AZMCP_MODE=off`. The deployment code always sets `http`, so this is a manual change in the portal that the
  next apply would put back; use it to stop collection quickly, not as a lasting state.
- **Remove the deployment.** **This deletes everything this page created, including the app registration and the
  role assignments, and cannot be undone** (running the steps again creates new ones with new ids). From the same
  folder, with step 4 done again if the window is new:

    ```powershell
    terraform destroy
    ```

    Terraform lists what it will delete and asks you to type `yes`. You should see
    `Destroy complete! Resources: 12 destroyed.` A published image is not affected: it stays on Docker Hub.

See also [Deployment](deployment.md) for a lab server, [Configuration](configuration.md) for every setting, and
[Known limitations](known-limitations.md).
