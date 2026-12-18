"""The MCP host: the appliance as a client of Azure MCP Server 3.0.0 (website proposal, sections 10 and 13).

`contract` pins the server and the tool allow-list; `host` is the client over stdio (the development model), a
recorded host that replays fictional results from `samples/azure-mcp`, and the client over HTTP to a hosted server
(ADR 0008); `collect` runs the standard collection sequence and turns every result into observed evidence. Over stdio
the server authenticates with the developer's own credential chain and the appliance never sees a token. Over HTTP
the appliance holds one token in memory, for the Azure MCP application only, asked from its own managed identity
(`identity`); no secret is stored anywhere, and that token cannot be used against Azure itself.
"""

from cloud_crawler_appliance.mcp_host.collect import collect
from cloud_crawler_appliance.mcp_host.contract import (
    ALLOWED_TOOLS,
    NAMESPACES,
    PIN,
    http_server_args,
    is_pinned_version,
    server_params,
)
from cloud_crawler_appliance.mcp_host.errors import RUN_FAILURE_TEXT, HostError
from cloud_crawler_appliance.mcp_host.host import (
    AzureMcpHost,
    HttpAzureMcpHost,
    RecordedAzureMcpHost,
    StdioAzureMcpHost,
    ToolResult,
    evidence_from_result,
)

__all__ = [
    "ALLOWED_TOOLS",
    "NAMESPACES",
    "PIN",
    "RUN_FAILURE_TEXT",
    "AzureMcpHost",
    "HostError",
    "HttpAzureMcpHost",
    "RecordedAzureMcpHost",
    "StdioAzureMcpHost",
    "ToolResult",
    "collect",
    "evidence_from_result",
    "http_server_args",
    "is_pinned_version",
    "server_params",
]
