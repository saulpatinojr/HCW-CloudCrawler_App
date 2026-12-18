"""The one error the host raises, and the fixed codes of the hosted (HTTP) connection (ADR 0008, decision 3.5)."""

from __future__ import annotations

# Nothing answered at all: the connection was refused, dropped or never made, or something that is not the Azure
# MCP Server answered in its place (a gateway error, a wrong path).
SERVER_UNREACHABLE = "server_unreachable"
# The server accepted the request and did not answer within CC_AZMCP_READ_TIMEOUT_SECONDS.
SERVER_TIMEOUT = "server_timeout"
# Azure MCP Server refused the token (401 twice, or 403: the identity does not hold the application role).
SERVER_AUTH = "server_auth"
# The container's identity endpoint gave no token, so nothing was sent to the server.
IDENTITY_UNAVAILABLE = "identity_unavailable"
# The server is not the pinned version, or did not say which version it is.
SERVER_VERSION = "server_version"

# Another collection run holds the one connection to Azure MCP Server, and did not finish within the wait. Not one
# of the five codes of ADR 0008: it is the word the engine's log list already has for a concurrency limit.
OVERLOADED = "overloaded"

# What a person reads when a run could not start, by code. Each says what happened and that nothing was invented.
RUN_FAILURE_TEXT = {
    SERVER_UNREACHABLE: "Azure MCP Server could not be reached, so nothing was collected and no evidence was written",
    SERVER_TIMEOUT: "Azure MCP Server did not answer in time, so nothing was collected and no evidence was written",
    SERVER_AUTH: "Azure MCP Server refused the appliance's sign-in, so nothing was collected and no evidence was "
    "written",
    IDENTITY_UNAVAILABLE: "the appliance could not get a token from its managed identity, so nothing was sent to "
    "Azure MCP Server and no evidence was written",
    SERVER_VERSION: "the server that answered is not Azure MCP Server 3.0.0, so nothing was collected and no "
    "evidence was written",
    OVERLOADED: "another collection run is still using the connection to Azure MCP Server, so this one did not "
    "start: nothing was collected and no evidence was written. Try again when the other run has finished",
}


class HostError(RuntimeError):
    """A refusal or failure of the host. The message is content-free (a code and a tool name)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
