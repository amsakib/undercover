"""The records the agent decides from: policies and claim history."""

from typing import Any

from fastapi import APIRouter

from backend.auth import AgentOrHandler
from backend.db import DB, fetch
from backend.tables import customers, policies

router = APIRouter(prefix="/api", dependencies=[AgentOrHandler])


@router.get("/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: DB) -> dict[str, Any]:
    """Get one policy."""
    return fetch(conn, policies, policy_id)


@router.get("/customers/{customer_id}/claim-history", operation_id="get_claim_history")
def get_claim_history(customer_id: str, conn: DB) -> list[dict[str, Any]]:
    """Get a customer's earlier claims, without their personal details."""
    return fetch(conn, customers, customer_id)["previous_claims"]
