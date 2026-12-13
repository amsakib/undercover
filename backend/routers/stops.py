"""Stopping the agent's work on one claim, and carrying it on: what a handler asks
for, and the agent's side of a stop."""

from typing import Any

from fastapi import APIRouter

from backend import agent_service
from backend.auth import AgentKey, Handler, SignedIn
from backend.claim_records import (
    claim_record,
    claim_row,
    mark_stopped,
    move_claim,
    refuse_a_copy,
    require_status,
)
from backend.db import DB
from backend.stop_records import (
    ask_to_stop,
    being_worked,
    stopped_by,
    stops_asked,
)

router = APIRouter(prefix="/api/claims")


@router.post("/{claim_id}/stop", operation_id="stop_claim")
def stop_claim(claim_id: str, handler: SignedIn, conn: DB) -> dict[str, Any]:
    """Stop the agent's work on a claim in progress, as the signed-in handler: before
    its next model call, or at once when no agent is on it."""
    refuse_a_copy(conn, claim_id)
    # Holds the claim's row, so the agent can't finish it meanwhile
    move_claim(conn, claim_id, "in_progress", status="in_progress")
    if being_worked(conn, [claim_id]):
        ask_to_stop(conn, claim_id, handler["handler_id"])
    else:
        mark_stopped(conn, claim_id, stopped_by(handler))
    conn.commit()
    return claim_record(conn, claim_id)


@router.post(
    "/{claim_id}/resume",
    status_code=202,
    operation_id="resume_stopped_claim",
    dependencies=[Handler],
)
def resume_stopped_claim(claim_id: str, conn: DB) -> dict[str, Any]:
    """Have the agent carry a stopped claim on from where it got to. The agent takes
    the claim before it answers, so one it didn't accept stays stopped."""
    require_status(conn, claim_id, "stopped")
    conn.commit()
    agent_service.carry_claim_on(claim_id)
    return claim_record(conn, claim_id)


@router.get("/{claim_id}/stop", operation_id="get_claim_stop", dependencies=[AgentKey])
def get_claim_stop(claim_id: str, conn: DB) -> dict[str, bool]:
    """Say whether the agent should stop working on a claim."""
    stopped = claim_row(conn, claim_id).status == "stopped"
    return {"stop": stopped or bool(stops_asked(conn, [claim_id]))}


@router.post(
    "/{claim_id}/stopped", operation_id="record_claim_stopped", dependencies=[AgentKey]
)
def record_claim_stopped(claim_id: str, conn: DB) -> dict[str, Any]:
    """Record that the agent has stopped working on a claim as it was asked to.
    Nothing changes when no stop is waiting, such as when this is repeated."""
    reason = stops_asked(conn, [claim_id]).get(claim_id)
    if reason and claim_row(conn, claim_id).status == "in_progress":
        mark_stopped(conn, claim_id, reason)
        conn.commit()
    return claim_record(conn, claim_id)
