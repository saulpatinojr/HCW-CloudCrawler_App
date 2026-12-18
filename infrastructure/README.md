# Infrastructure

| Path | What |
| --- | --- |
| `docker/Dockerfile` | The appliance image: hash-pinned runtime set, engine and application as source trees, uid 10001, pip removed, health check on `/api/health`. |
| `docker/versions.env` | The base image tag and digest every `FROM` must match. The Dockerfile writes the same digest out in full on each `FROM` line, so when you change one, change the other in the same pull request. `scripts/check-versions.sh` (run by the `lint` job of `ci.yml` and by `make lint`) fails when they disagree. |

To move the base image: resolve the new digest (`docker buildx imagetools inspect python:<tag>`, copy the `Digest:` line of
the index), change `versions.env` and both `FROM` lines of the Dockerfile together, then run `bash scripts/scan-image.sh`.
The scan (`.github/workflows/image-scan.yml`, also run weekly) fails on a HIGH or CRITICAL finding that has a fix; the
findings without a fix are recorded in `.trivyignore.yaml` at the repository root (README, "Image scan and accepted risk").

Not yet in this slice: a published image, the second container app that runs
Microsoft's Azure MCP Server 3.0.0 image, the Terraform root that deploys both
to Azure Container Apps with their managed identities, and the app
registrations for the on-behalf-of flow. The plan for the first three is
[ADR 0008](../docs/adr/0008-hosted-run-on-container-apps-with-azure-mcp-over-http.md);
the application's side of it (`CC_AZMCP_MODE=http`) is built and is not yet
run against Azure. Nothing in this folder names a
tenant, subscription, region, resource group or DNS name.
