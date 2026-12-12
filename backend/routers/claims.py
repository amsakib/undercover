"""The claims queue and each claim's lifecycle: start, steps and release."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, select

from backend.auth import AgentKey, AgentOrHandler, Handler
from backend.claim_records import (
    add_step,
    claim_record,
    claim_row,
    require_status,
    set_claim,
)
from backend.db import DB
from backend.round_records import spending
from backend.schemas import ClaimStart, Release, Step
from backend.tables import claims, customers, decisions, runs, steps

MAX_ATTEMPTS = 2

router = APIRouter(prefix="/api/claims")


def refuse_for_a_round_that_cant_go_on(conn: Connection, claim_id: str) -> None:
    """A 409 for a claim of a round's evaluation once the round is stopped or has
    spent its limit, so no new claim starts in it."""
    round_id = conn.scalar(
        select(runs.c.round_id)
        .join(claims, claims.c.evaluation_id == runs.c.run_id)
        .where(claims.c.claim_id == claim_id)
    )
    if round_id is None:
        return
    found = spending(conn, round_id)
    if found["stopped"]:
        raise HTTPException(409, f"Round {round_id} was stopped")
    if found["left"] <= 0:
        raise HTTPException(409, f"Round {round_id} has spent its limit")


@router.get("", operation_id="list_claims", dependencies=[AgentOrHandler])
def list_claims(conn: DB) -> list[dict[str, Any]]:
    """List the claims queue in order, without evaluations' copies: each claim's
    status, the customer's name for the handlers, and the decision once there is
    one."""
    rows = conn.execute(
        select(
            claims.c.status,
            claims.c.attempts,
            claims.c.thread_id,
            claims.c.data,
            customers.c.data.label("customer"),
            decisions.c.decision,
            decisions.c.payout,
        )
        .join(customers, customers.c.customer_id == claims.c.customer_id)
        .outerjoin(decisions, decisions.c.claim_id == claims.c.claim_id)
        .where(claims.c.evaluation_id.is_(None))
        .order_by(claims.c.position)
    )
    fields = ("claim_id", "claim_type", "summary", "submitted_on", "amount_claimed")
    return [
        {k: row.data[k] for k in fields}
        | {
            "customer_name": row.customer["name"],
            "status": row.status,
            "attempts": row.attempts,
            "thread_id": row.thread_id,
            "decision": (
                {"decision": row.decision, "payout": row.payout}
                if row.decision
                else None
            ),
        }
        for row in rows
    ]


@router.get("/{claim_id}", operation_id="get_claim", dependencies=[AgentOrHandler])
def get_claim(claim_id: str, conn: DB) -> dict[str, Any]:
    """Get one claim in full, with its decision and payment if any."""
    return claim_record(conn, claim_id)


@router.post("/{claim_id}/start", operation_id="start_claim", dependencies=[AgentKey])
def start_claim(claim_id: str, start: ClaimStart, conn: DB) -> dict[str, Any]:
    """Start work on a waiting claim on a new thread of the agent's."""
    require_status(conn, claim_id, "waiting")
    refuse_for_a_round_that_cant_go_on(conn, claim_id)
    set_claim(
        conn,
        claim_id,
        status="in_progress",
        thread_id=start.thread_id,
        resume_heard_at=None,
    )
    conn.commit()
    return claim_record(conn, claim_id)


@router.post(
    "/{claim_id}/release", operation_id="release_claim", dependencies=[AgentKey]
)
def release_claim(claim_id: str, release: Release, conn: DB) -> dict[str, Any]:
    """Put a claim that failed before its decision back in the queue, counting
    the attempt."""
    require_status(conn, claim_id, "in_progress")
    if claim_record(conn, claim_id)["decision"] is not None:
        raise HTTPException(409, f"Claim {claim_id} has a decision")
    attempts = claim_row(conn, claim_id).attempts + 1
    status = "needs_handler" if attempts >= MAX_ATTEMPTS else "waiting"
    set_claim(conn, claim_id, status=status, attempts=attempts)
    add_step(conn, claim_id, "error", release.reason)
    conn.commit()
    return claim_record(conn, claim_id)


@router.post("/{claim_id}/steps", operation_id="record_step", dependencies=[AgentKey])
def record_step(claim_id: str, step: Step, conn: DB) -> dict[str, str]:
    """Record one step of the agent's work on a claim."""
    claim_row(conn, claim_id)
    add_step(conn, claim_id, step.kind, step.text, step.detail)
    conn.commit()
    return {"status": "recorded"}


@router.get("/{claim_id}/steps", operation_id="list_steps", dependencies=[Handler])
def list_steps(claim_id: str, conn: DB) -> list[dict[str, Any]]:
    """List the steps of the agent's work on a claim, in order."""
    claim_row(conn, claim_id)
    rows = conn.execute(
        select(steps.c.step_id, steps.c.kind, steps.c.text, steps.c.detail, steps.c.at)
        .where(steps.c.claim_id == claim_id)
        .order_by(steps.c.step_id)
    )
    return [dict(row._mapping) for row in rows]
