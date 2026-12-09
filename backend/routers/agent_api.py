"""The claim agent's own API: an OpenAPI document of only the operations the claim
agent uses, for a gateway to turn into its tools."""

from typing import Any

from fastapi import APIRouter, Request
from fastapi.openapi.utils import get_openapi
from fastapi.routing import iter_route_contexts

from backend.auth import AgentOrHandler

AGENT_OPERATIONS = (
    "get_claim",
    "get_policy",
    "get_claim_history",
    "get_plan",
    "get_contents",
    "get_section",
    "search_documents",
    "calculate_payout",
    "record_decision",
    "pay_claim",
)

router = APIRouter(prefix="/api/agent")


@router.get(
    "/openapi.json", operation_id="get_agent_openapi", dependencies=[AgentOrHandler]
)
def get_agent_openapi(request: Request) -> dict[str, Any]:
    """Get the OpenAPI document of the claim agent's operations only."""
    app = request.app
    return get_openapi(
        title=f"{app.title} claim agent",
        version=app.version,
        routes=[
            r
            for r in iter_route_contexts(app.routes)
            if getattr(r, "operation_id", None) in AGENT_OPERATIONS
        ],
    )
