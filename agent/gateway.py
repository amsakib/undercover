"""The Gateway route: the app's operations and the context layer's tools as MCP
tools on the AgentCore Gateway at UNDERCOVER_GATEWAY_URL, each request signed
with AWS Signature Version 4 for bedrock-agentcore, so the Gateway's Policy
covers every call."""

import os
from collections.abc import Generator
from typing import Any

import httpx
from boto3 import Session
from botocore.auth import SigV4Auth as BotocoreSigV4Auth
from botocore.awsrequest import AWSRequest
from langchain_mcp_adapters.sessions import StreamableHttpConnection

from agent import connections, mcp_calls
from agent.mcp_calls import Target

SERVICE = "bedrock-agentcore"
SIGNED_HEADERS = ("Authorization", "X-Amz-Date", "X-Amz-Security-Token")


def url() -> str | None:
    """The Gateway's address, when the agent uses one."""
    return os.getenv("UNDERCOVER_GATEWAY_URL")


class SigV4Auth(httpx.Auth):
    """Sign each request with AWS Signature Version 4, as boto3 signs its own."""

    requires_request_body = True

    def __init__(self, session: Session) -> None:
        self.credentials = session.get_credentials()
        self.region = session.region_name

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response]:
        headers = {
            "Host": request.url.netloc.decode(),
            "Content-Type": request.headers.get("content-type", ""),
        }
        signed = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers=headers,
        )
        frozen = self.credentials.get_frozen_credentials()
        BotocoreSigV4Auth(frozen, SERVICE, self.region).add_auth(signed)
        for name in SIGNED_HEADERS:
            if name in signed.headers:
                request.headers[name] = signed.headers[name]
        yield request


def tool_name(target: Target, operation: str) -> str:
    """The Gateway's name for a target's tool, such as undercover-app___get_claim."""
    return f"{target}___{operation}"


def call(target: Target, operation: str, arguments: dict[str, Any]) -> Any:
    """Call one of a target's tools through the Gateway."""
    connection: StreamableHttpConnection = {
        "transport": "streamable_http",
        "url": os.environ["UNDERCOVER_GATEWAY_URL"],
        "auth": SigV4Auth(connections.aws_session()),
    }
    return mcp_calls.call_tool(connection, tool_name(target, operation), arguments)
