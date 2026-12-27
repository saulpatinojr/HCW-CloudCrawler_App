# Infrastructure

| Path | What |
| --- | --- |
| `docker/Dockerfile` | The appliance image: hash-pinned runtime set, engine and application as source trees, uid 10001, pip removed, health check on `/api/health`. |
| `docker/versions.env` | The base image tag and digest every `FROM` must match. The Dockerfile writes the same digest out in full on each `FROM` line, so when you change one, change the other in the same pull request. `scripts/check-versions.sh` (run by the `lint` job of `ci.yml` and by `make lint`) fails when they disagree. |
| `terraform/appliance-azure/` | The deployment code for Azure Container Apps ([ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/), decision 6): one environment, two container apps with internal ingress only, two managed identities, Reader for the Azure MCP identity on the scopes the owner lists, the Azure MCP server's app registration with its one application role, and, when asked for, a storage account that keeps the appliance's records. No password, certificate or stored secret. |
| `terraform/appliance-azure/cleanup.ps1` | Removes everything that folder deployed, and checks with Azure and Entra that it is gone. See "Remove a deployment" below. |
| `terraform/appliance-azure/azure-mcp-args.json` | What the Azure MCP container is started with. A copy of `http_server_args()` in `src/cloud_crawler_appliance/mcp_host/contract.py`; `tests/unit/test_terraform_appliance.py` fails when they differ. Change `contract.py` first. |

To move the base image: resolve the new digest (`docker buildx imagetools inspect python:<tag>`, copy the `Digest:` line of
the index), change `versions.env` and both `FROM` lines of the Dockerfile together, then run `bash scripts/scan-image.sh`.
The scan (`.github/workflows/image-scan.yml`, also run weekly) fails on a HIGH or CRITICAL finding that has a fix; the
findings without a fix are recorded in `.trivyignore.yaml` at the repository root (README, "Image scan and accepted risk").

`docker/versions.env` also records Microsoft's Azure MCP Server image (`AZURE_MCP_IMAGE`, `AZURE_MCP_IMAGE_DIGEST`).
No Dockerfile reads those two lines; `scripts/check-versions.sh` holds the Terraform default `azure_mcp_image_ref` to
them, so change the two together.

**Applied to one development environment on 2026-12-26, updated there to version 0.4.0 and removed again on 2026-12-27** (`VALIDATION.md`). CI formats, validates and tests the
Terraform with stand-ins for Azure (`terraform` job of `ci.yml`), with no sign-in. `terraform apply` is the owner's
step, after reading the plan:
[Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/). The image is published by `.github/workflows/publish-images.yml`
(README, "Releasing the image").

Not here yet: the settings for the on-behalf-of flow (forwarding a person's own
token) and a virtual network. Nothing in this folder names a tenant, subscription, region,
resource group or DNS name.

## Use a deployment from your computer

A deployment is closed to the outside until you list your own public address ([ADR 0009](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0009-the-appliance-may-be-opened-to-listed-addresses/)).
In PowerShell 7, on the computer that made the deployment:

1. Look up your address: `(Invoke-RestMethod https://api.ipify.org)`
2. In `terraform/appliance-azure/terraform.tfvars`, add `appliance_allowed_ip_ranges = ["<your address>/32"]`, then plan
   and apply as before. Only the appliance opens; the Azure MCP container never does. It
   needs the sign-in registration this folder makes, so it does not combine with `appliance_auth_audience`.
3. From the repository's top folder: `uv run scripts/cloud_crawler.py read`. Your browser opens once for the sign-in.
   You should see your resource groups, recommendations and policies. `tools` lists what else it can be asked.

There is also a web page: `terraform -chdir=infrastructure/terraform/appliance-azure output -raw web_page` prints its
address. Open it in a browser and choose **Sign in with Microsoft**. It exists from version 0.3.0 on.

A home address changes now and then. The command then says "Refused (403)": repeat steps 1 and 2. To close it again,
remove the line and apply.

## Keep the records, and read on a timer

Both are off until you turn them on, in `terraform/appliance-azure/terraform.tfvars`; then plan and apply as before.

- `keep_records = true` keeps decisions, answers, findings and evidence across restarts and updates. It adds one storage
  account to the resource group. The account has no key; only the appliance's own identity can read or write the one
  container the records are in. Older versions stay for a week, in case something has to be undone.
  The records made before you turn it on were in memory only, so the restart that turns it on starts with none.
  **Turning it off again deletes the account and the records in it.** So does changing `environment`, `location`,
  `location_short` or `tenant_id`, because the account is named after them. Save your decisions to files on the web
  page first (Decisions, "Save to a file").
- `read_every_hours = 12` reads your subscriptions every 12 hours and checks every accepted decision. What was read
  counts for 24 hours, so choose less than 24.

To see that it works, open `/api/health` on the appliance's address: `kept` should be `azure-storage` and `saveFailed`
`false`. On the first start Azure can take some minutes to let the new identity in. The appliance keeps trying for a
minute and a half, and is then started again by Azure, so a few restarts right after the change are normal.

## Remove a deployment

In PowerShell 7, on the computer that made the deployment (the record of what was created, `terraform.tfstate`, is
there), signed in with `az login`:

1. Go to the folder: `Set-Location infrastructure/terraform/appliance-azure`
2. See what would be removed, changing nothing: `./cleanup.ps1 -Preview`
3. Remove it: `./cleanup.ps1`, then type the resource group's name when asked. `./cleanup.ps1 -Yes` does not ask.

Allow up to half an hour: Azure takes long to remove the Container Apps environment (22 minutes on 2026-12-27).
If the deployment keeps its records, they are deleted with it. Azure may let an administrator recover the deleted
storage account for up to 14 days
([Microsoft Learn](https://learn.microsoft.com/azure/storage/common/storage-account-recover)); do not count on it.
It ends with `All <number> items are gone.` It works only from Terraform's record, so it cannot remove anything else. It
does not touch the published image on Docker Hub, and it cannot be undone. If it stops part-way, run it again:
it keeps a note of what it still has to check (`cleanup-pending.json`, never committed) and finishes that.
