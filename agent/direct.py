"""The direct route, when there is no Gateway: the app's operations through
`api.py` with the agent's key, and the context layer's tools over MCP at
UNDERCOVER_CONTEXT, or on the laptop beside the app."""

import os
from collections.abc import Callable
from typing import Any

from langchain_mcp_adapters.sessions import StreamableHttpConnection

from agent import api, mcp_calls
from agent.mcp_calls import Target

CONTEXT_URL = "http://127.0.0.1:8006/mcp"

APP_OPERATIONS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "get_claim": lambda a: api.claim(a["claim_id"]),
    "get_policy": lambda a: api.policy(a["policy_id"]),
    "get_claim_history": lambda a: api.claim_history(a["customer_id"]),
    "get_plan": lambda a: api.plan(a["plan"]),
    "get_contents": lambda a: api.contents(a["document"]),
    "get_section": lambda a: api.section(a["document"], a["section"]),
    "search_documents": lambda a: api.search(a["query"]),
    "calculate_payout": lambda a: api.calculate_payout(a.pop("claim_id"), a),
    "record_decision": lambda a: api.record_decision(a.pop("claim_id"), a),
    "pay_claim": lambda a: api.pay(a["claim_id"], a["amount"]),
}


def context_url() -> str:
    """The context layer's MCP endpoint."""
    return os.getenv("UNDERCOVER_CONTEXT", CONTEXT_URL)


def tool_name(target: Target, operation: str) -> str:
    """A tool's name on the direct route: the operation's own."""
    return operation


def call(target: Target, operation: str, arguments: dict[str, Any]) -> Any:
    """Call one of the app's operations or one of the context layer's tools."""
    if target == mcp_calls.APP:
        return APP_OPERATIONS[operation](dict(arguments))
    connection: StreamableHttpConnection = {
        "transport": "streamable_http",
        "url": context_url(),
    }
    return mcp_calls.call_tool(connection, operation, arguments)
