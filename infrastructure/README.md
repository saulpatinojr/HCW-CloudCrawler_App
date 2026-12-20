# Infrastructure

| Path | What |
| --- | --- |
| `docker/Dockerfile` | The appliance image: hash-pinned runtime set, engine and application as source trees, uid 10001, pip removed, health check on `/api/health`. |
| `docker/versions.env` | The base image tag and digest every `FROM` must match. The Dockerfile writes the same digest out in full on each `FROM` line, so when you change one, change the other in the same pull request. `scripts/check-versions.sh` (run by the `lint` job of `ci.yml` and by `make lint`) fails when they disagree. |
| `terraform/appliance-azure/` | The deployment code for Azure Container Apps ([ADR 0008](https://docs.hybridcloudworks.com/apps/cloud-crawler/decisions/0008-hosted-run-on-container-apps-with-azure-mcp-over-http/), decision 6): one environment, two container apps with internal ingress only, two managed identities, Reader for the Azure MCP identity on the scopes the owner lists, and the Azure MCP server's app registration with its one application role. No password, certificate or stored secret. |
| `terraform/appliance-azure/azure-mcp-args.json` | What the Azure MCP container is started with. A copy of `http_server_args()` in `src/cloud_crawler_appliance/mcp_host/contract.py`; `tests/unit/test_terraform_appliance.py` fails when they differ. Change `contract.py` first. |

To move the base image: resolve the new digest (`docker buildx imagetools inspect python:<tag>`, copy the `Digest:` line of
the index), change `versions.env` and both `FROM` lines of the Dockerfile together, then run `bash scripts/scan-image.sh`.
The scan (`.github/workflows/image-scan.yml`, also run weekly) fails on a HIGH or CRITICAL finding that has a fix; the
findings without a fix are recorded in `.trivyignore.yaml` at the repository root (README, "Image scan and accepted risk").

`docker/versions.env` also records Microsoft's Azure MCP Server image (`AZURE_MCP_IMAGE`, `AZURE_MCP_IMAGE_DIGEST`).
No Dockerfile reads those two lines; `scripts/check-versions.sh` holds the Terraform default `azure_mcp_image_ref` to
them, so change the two together.

**Nothing here has been applied.** CI formats, validates and tests the Terraform with stand-ins for Azure
(`terraform` job of `ci.yml`), with no sign-in. `terraform apply` is the owner's step, after reading the plan:
[Deploy to Azure](https://docs.hybridcloudworks.com/apps/cloud-crawler/deploy-to-azure/). The image is published by `.github/workflows/publish-images.yml`,
which is switched off until the owner turns it on (README, "Releasing the image"); no image has been published.

Not here yet: the app registrations for the on-behalf-of flow (forwarding a person's own token), a virtual network,
and a database for the ledger. Nothing in this folder names a tenant, subscription, region, resource group or DNS
name.
