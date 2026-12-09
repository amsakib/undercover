"""The one way the agent calls a tool on an MCP server: the Gateway, or the context
layer when there is no Gateway.

Each call opens a session of its own and runs on an event loop of its own, which
it closes without setting or clearing the thread's loop, so the agent's graphs
stay synchronous.
"""

import asyncio
import json
from typing import Any, Literal

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import StreamableHttpConnection
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, TextContent

from agent import api

Target = Literal["undercover-app", "undercover-context"]
APP: Target = "undercover-app"
CONTEXT: Target = "undercover-context"
SERVER = "server"
GATEWAY_REFUSAL = "Refused by the Gateway"


class GatewayRefused(api.Refused):
    """The Gateway's Policy refused a call before it reached its target."""


def call_tool(
    connection: StreamableHttpConnection, name: str, arguments: dict[str, Any]
) -> Any:
    """Call one tool and return its JSON answer.

    A tool's own error raises api.Refused with its text, and an MCP error, the
    Gateway's refusal, raises GatewayRefused.
    """
    with asyncio.Runner(loop_factory=asyncio.new_event_loop) as runner:
        answer = runner.run(call(connection, name, arguments))
    if isinstance(answer, McpError):
        message = f"{GATEWAY_REFUSAL}: {answer.error.message}"
        raise GatewayRefused(message) from answer
    text = "".join(b.text for b in answer.content if isinstance(b, TextContent))
    if answer.isError:
        raise api.Refused(text)
    return json.loads(text)


async def call(
    connection: StreamableHttpConnection, name: str, arguments: dict[str, Any]
) -> CallToolResult | McpError:
    """Call one tool in a session of its own, returning an MCP error rather than
    raising it inside the session, which would wrap it in an ExceptionGroup."""
    client = MultiServerMCPClient({SERVER: connection})
    async with client.session(SERVER) as session:
        try:
            return await session.call_tool(name, arguments)
        except McpError as error:
            return error
