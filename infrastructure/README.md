# Infrastructure

| Path | What |
| --- | --- |
| `docker/Dockerfile` | The appliance image: hash-pinned runtime set, engine and application as source trees, uid 10001, pip removed, health check on `/api/health`. |
| `docker/versions.env` | The base image tag and digest every `FROM` must match. The Dockerfile writes the same digest out in full on each `FROM` line, so when you change one, change the other in the same pull request. `scripts/check-versions.sh` (run by the `lint` job of `ci.yml` and by `make lint`) fails when they disagree. |
| `terraform/appliance-azure/` | The deployment code for Azure Container Apps ([ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/), decision 6): one environment, two container apps with internal ingress only, two managed identities, Reader for the Azure MCP identity on the scopes the owner lists, and the Azure MCP server's app registration with its one application role. No password, certificate or stored secret. |
| `terraform/appliance-azure/cleanup.ps1` | Removes everything that folder deployed, and checks with Azure and Entra that it is gone. See "Remove a deployment" below. |
| `terraform/appliance-azure/azure-mcp-args.json` | What the Azure MCP container is started with. A copy of `http_server_args()` in `src/cloud_crawler_appliance/mcp_host/contract.py`; `tests/unit/test_terraform_appliance.py` fails when they differ. Change `contract.py` first. |

To move the base image: resolve the new digest (`docker buildx imagetools inspect python:<tag>`, copy the `Digest:` line of
the index), change `versions.env` and both `FROM` lines of the Dockerfile together, then run `bash scripts/scan-image.sh`.
The scan (`.github/workflows/image-scan.yml`, also run weekly) fails on a HIGH or CRITICAL finding that has a fix; the
findings without a fix are recorded in `.trivyignore.yaml` at the repository root (README, "Image scan and accepted risk").

`docker/versions.env` also records Microsoft's Azure MCP Server image (`AZURE_MCP_IMAGE`, `AZURE_MCP_IMAGE_DIGEST`).
No Dockerfile reads those two lines; `scripts/check-versions.sh` holds the Terraform default `azure_mcp_image_ref` to
them, so change the two together.

**Applied to one development environment on 2026-12-26, and updated there to version 0.3.0 the same day** (`VALIDATION.md`). CI formats, validates and tests the
Terraform with stand-ins for Azure (`terraform` job of `ci.yml`), with no sign-in. `terraform apply` is the owner's
step, after reading the plan:
[Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/). The image is published by `.github/workflows/publish-images.yml`
(README, "Releasing the image").

Not here yet: the settings for the on-behalf-of flow (forwarding a person's own
token), a virtual network, and a database for the ledger. Nothing in this folder names a tenant, subscription, region,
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

## Remove a deployment

In PowerShell 7, on the computer that made the deployment (the record of what was created, `terraform.tfstate`, is
there), signed in with `az login`:

1. Go to the folder: `Set-Location infrastructure/terraform/appliance-azure`
2. See what would be removed, changing nothing: `./cleanup.ps1 -Preview`
3. Remove it: `./cleanup.ps1`, then type the resource group's name when asked. `./cleanup.ps1 -Yes` does not ask.

It ends with `All <number> items are gone.` It works only from Terraform's record, so it cannot remove anything else. It
does not touch the published image on Docker Hub, and it cannot be undone. If it stops part-way, run it again:
it keeps a note of what it still has to check (`cleanup-pending.json`, never committed) and finishes that.
