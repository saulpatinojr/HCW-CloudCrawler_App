# Architecture decision records

One file per decision, numbered in order: `NNNN-short-title.md`, starting at
`0001`. Copy `template.md`. A decision that replaces an earlier one sets the
earlier record's status to **Superseded by NNNN** rather than editing its
content.

Propose a decision with the **Architecture decision record** issue form; once
accepted, record it here and link the issue.

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-pin-azure-mcp-server-3-0-0.md) | Azure MCP Server is pinned to 3.0.0 and consumed as a separate process | Accepted |
| [0002](0002-engine-moves-downstream-unchanged.md) | The engine is seeded here and moves downstream to the AddOn unchanged | Accepted |
| [0003](0003-the-addon-never-calls-azure.md) | Only the App edition and the website call Azure MCP; the AddOn never calls Azure | Accepted |
| [0004](0004-entra-token-validation-on-api-and-mcp.md) | Validate Microsoft Entra access tokens on /api and /mcp, and take the actor from the token | Accepted |
| [0005](0005-terraform-evidence-is-read-through-a-provider-type-table.md) | Terraform state and plan are read through a provider-type table, and what Terraform cannot say stays unknown | Proposed |
| [0006](0006-dependabot-pull-requests-regenerate-the-lockfile-export.md) | Dependabot edits uv.lock only, and a workflow regenerates the lockfile export on its pull requests | Proposed |
| [0007](0007-the-repository-is-mit-licensed.md) | The repository and the cloud-crawler-core engine are MIT-licensed | Accepted |
| [0008](0008-hosted-run-on-container-apps-with-azure-mcp-over-http.md) | The App runs hosted on Azure Container Apps beside its own Azure MCP Server 3.0.0, under managed identities | Accepted |

Next number: 0009.
