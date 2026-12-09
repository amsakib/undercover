"""Stand-ins on localhost for the AgentCore Gateway and the context layer.

The stand-in context layer has one tool, `lookup_term`, which refuses the term
"nothing".

The stand-in Gateway is an MCP server whose tools are named after their target,
such as `undercover-app___get_claim`. It forwards the app's operations to the
test app and the context layer's tools to the context server, as the direct
route does, records each call and the Authorization header it came with, and
refuses a payment over $1,000 with an MCP error, as the Gateway's Policy does.
"""

import json
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Any, cast

import anyio
import uvicorn
from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import McpError
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from agent import direct
from agent.mcp_calls import Target

PAYMENT_LIMIT = 1000
DENIED = "Tool Execution Denied: the policy engine refused the call"


@contextmanager
def serving(app: ASGIApp) -> Iterator[str]:
    """Serve an app with uvicorn on a free port, on a thread of its own."""
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join()


@dataclass
class Gateway:
    """What the stand-in Gateway was asked, and the tools it refuses."""

    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    signatures: list[str] = field(default_factory=list)
    denied: set[str] = field(default_factory=set)

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def refuses(self, name: str, arguments: dict[str, Any]) -> bool:
        over = name == "undercover-app___pay_claim" and (
            arguments["amount"] > PAYMENT_LIMIT
        )
        return over or name in self.denied


class Endpoint:
    """The MCP endpoint, recording each request's Authorization header."""

    def __init__(self, manager: StreamableHTTPSessionManager, gateway: Gateway):
        self.manager = manager
        self.gateway = gateway

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = dict(scope["headers"])
        self.gateway.signatures.append(headers.get(b"authorization", b"").decode())
        await self.manager.handle_request(scope, receive, send)


def mcp_app(server: Server, endpoint: Any) -> Starlette:
    """An app serving an MCP server at /mcp, as the Gateway does."""
    manager = StreamableHTTPSessionManager(app=server, stateless=True)

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with manager.run():
            yield

    return Starlette(
        routes=[Route("/mcp", endpoint=endpoint(manager))], lifespan=lifespan
    )


def gateway_server(gateway: Gateway) -> Server:
    """The stand-in Gateway's MCP server."""
    server = Server("undercover-gateway")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return []

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[Any]:
        target, operation = name.split("___")
        found = await anyio.to_thread.run_sync(
            lambda: direct.call(cast(Target, target), operation, arguments)
        )
        return [types.TextContent(type="text", text=json.dumps(found))]

    answer = server.request_handlers[types.CallToolRequest]

    async def guarded(request: types.CallToolRequest) -> types.ServerResult:
        name, arguments = request.params.name, request.params.arguments or {}
        gateway.calls.append((name, arguments))
        if gateway.refuses(name, arguments):
            raise McpError(types.ErrorData(code=-32002, message=DENIED))
        return await answer(request)

    server.request_handlers[types.CallToolRequest] = guarded
    return server


@contextmanager
def stand_in_gateway() -> Iterator[tuple[str, Gateway]]:
    """Serve a stand-in Gateway, yielding its MCP address and what it records."""
    gateway = Gateway()
    app = mcp_app(gateway_server(gateway), lambda m: Endpoint(m, gateway))
    with serving(app) as url:
        yield f"{url}/mcp", gateway


def stand_in_context() -> FastMCP:
    """A context layer with one tool."""
    server = FastMCP("undercover-context", stateless_http=True, json_response=True)

    @server.tool()
    def lookup_term(term: str) -> dict[str, str]:
        """Look up a term."""
        if term == "nothing":
            raise ToolError(f"No term {term}")
        return {"term": term}

    return server


@contextmanager
def stand_in_context_layer() -> Iterator[str]:
    """Serve the stand-in context layer, yielding its MCP address."""
    with serving(stand_in_context().streamable_http_app()) as url:
        yield f"{url}/mcp"
