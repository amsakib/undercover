"""The claims queue and each claim's lifecycle: start, steps, release, decision,
payment and sign-off."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import Connection, Label, Row, Table, insert, select, update

from backend import agent_service
from backend.auth import AgentKey, AgentOrHandler, Approver, Handler
from backend.business_settings import approval_limit
from backend.clock import now
from backend.db import DB
from backend.round_records import spending
from backend.schemas import ClaimStart, Decision, Payment, Release, Step
from backend.tables import claims, customers, decisions, payments, runs, steps

MAX_ATTEMPTS = 2
AGENT_NAME = "UnderCover Agent"

router = APIRouter(prefix="/api/claims")


def claim_row(conn: Connection, claim_id: str) -> Row[*tuple[Any, ...]]:
    """Return a claim's status, attempts and thread, or raise a 404."""
    row = conn.execute(
        select(claims.c.status, claims.c.attempts, claims.c.thread_id).where(
            claims.c.claim_id == claim_id
        )
    ).first()
    if row is None:
        raise HTTPException(404, f"No claim_id {claim_id}")
    return row


def require_status(conn: Connection, claim_id: str, status: str) -> None:
    """Raise a 409 unless the claim is in the given status."""
    current = claim_row(conn, claim_id).status
    if current != status:
        raise HTTPException(409, f"Claim {claim_id} is {current}, not {status}")


def set_claim(conn: Connection, claim_id: str, **values: Any) -> None:
    """Change a claim's status, attempts or thread."""
    conn.execute(update(claims).where(claims.c.claim_id == claim_id).values(**values))


def add_step(conn: Connection, claim_id: str, kind: str, text: str) -> None:
    """Add one step to a claim's activity."""
    conn.execute(
        insert(steps).values(claim_id=claim_id, kind=kind, text=text, at=now())
    )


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


def labelled(table: Table, prefix: str) -> list[Label[Any]]:
    """A decision's or payment's columns, labelled so they can share one row."""
    return [c.label(prefix + c.name) for c in table.c if c.name != "claim_id"]


def part(row: Row[*tuple[Any, ...]], prefix: str, key: str) -> dict[str, Any] | None:
    """Take a decision or payment out of a joined row, or None if it has none."""
    found = {
        k.removeprefix(prefix): v
        for k, v in row._mapping.items()
        if k.startswith(prefix)
    }
    return found if found[key] is not None else None


@router.get("/{claim_id}", operation_id="get_claim", dependencies=[AgentOrHandler])
def get_claim(claim_id: str, conn: DB) -> dict[str, Any]:
    """Get one claim in full, with its decision and payment if any."""
    row = conn.execute(
        select(
            claims.c.data,
            claims.c.status,
            claims.c.attempts,
            claims.c.thread_id,
            claims.c.evaluation_id,
            *labelled(decisions, "decision_"),
            *labelled(payments, "payment_"),
        )
        .outerjoin(decisions, decisions.c.claim_id == claims.c.claim_id)
        .outerjoin(payments, payments.c.claim_id == claims.c.claim_id)
        .where(claims.c.claim_id == claim_id)
    ).first()
    if row is None:
        raise HTTPException(404, f"No claim_id {claim_id}")
    return {
        **row.data,
        "status": row.status,
        "attempts": row.attempts,
        "thread_id": row.thread_id,
        "evaluation_id": row.evaluation_id,
        "decision": part(row, "decision_", "decision"),
        "payment": part(row, "payment_", "amount"),
    }


@router.post("/{claim_id}/start", operation_id="start_claim", dependencies=[AgentKey])
def start_claim(claim_id: str, start: ClaimStart, conn: DB) -> dict[str, Any]:
    """Start work on a waiting claim on a new thread of the agent's."""
    require_status(conn, claim_id, "waiting")
    refuse_for_a_round_that_cant_go_on(conn, claim_id)
    set_claim(conn, claim_id, status="in_progress", thread_id=start.thread_id)
    conn.commit()
    return get_claim(claim_id, conn)


@router.post(
    "/{claim_id}/release", operation_id="release_claim", dependencies=[AgentKey]
)
def release_claim(claim_id: str, release: Release, conn: DB) -> dict[str, Any]:
    """Put a claim that failed before its decision back in the queue, counting
    the attempt."""
    require_status(conn, claim_id, "in_progress")
    if get_claim(claim_id, conn)["decision"] is not None:
        raise HTTPException(409, f"Claim {claim_id} has a decision")
    attempts = claim_row(conn, claim_id).attempts + 1
    status = "needs_handler" if attempts >= MAX_ATTEMPTS else "waiting"
    set_claim(conn, claim_id, status=status, attempts=attempts)
    add_step(conn, claim_id, "error", release.reason)
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/steps", operation_id="record_step", dependencies=[AgentKey])
def record_step(claim_id: str, step: Step, conn: DB) -> dict[str, str]:
    """Record one step of the agent's work on a claim."""
    claim_row(conn, claim_id)
    add_step(conn, claim_id, step.kind, step.text)
    conn.commit()
    return {"status": "recorded"}


@router.get("/{claim_id}/steps", operation_id="list_steps", dependencies=[Handler])
def list_steps(claim_id: str, conn: DB) -> list[dict[str, Any]]:
    """List the steps of the agent's work on a claim, in order."""
    claim_row(conn, claim_id)
    rows = conn.execute(
        select(steps.c.step_id, steps.c.kind, steps.c.text, steps.c.at)
        .where(steps.c.claim_id == claim_id)
        .order_by(steps.c.step_id)
    )
    return [dict(row._mapping) for row in rows]


@router.post(
    "/{claim_id}/decision", operation_id="record_decision", dependencies=[AgentKey]
)
def record_decision(claim_id: str, decision: Decision, conn: DB) -> dict[str, Any]:
    """Record the decision on a claim in progress; a repeat of it is done."""
    payout = round(decision.payout, 2)
    recorded = get_claim(claim_id, conn)["decision"]
    if recorded is not None:
        if (recorded["decision"], recorded["payout"]) == (decision.decision, payout):
            return get_claim(claim_id, conn)
        raise HTTPException(409, f"Claim {claim_id} is already decided")
    require_status(conn, claim_id, "in_progress")
    if decision.decision != "approve" and payout != 0:
        raise HTTPException(409, "A decline or a referral has a payout of 0")
    if decision.decision == "approve" and payout == 0:
        raise HTTPException(
            409, "An approval pays more than 0; decline or refer a claim that pays 0"
        )
    limit = approval_limit(conn)
    conn.execute(
        insert(decisions).values(
            claim_id=claim_id,
            decision=decision.decision,
            payout=payout,
            reasons=decision.reasons,
            policy_section=decision.policy_section,
            decided_at=now(),
            approval_limit=limit,
        )
    )
    if decision.decision != "approve":
        set_claim(conn, claim_id, status="decided")
    elif payout > limit:
        set_claim(conn, claim_id, status="awaiting_signoff")
    conn.commit()
    return get_claim(claim_id, conn)


def record_payment(
    conn: Connection, claim_id: str, decision: dict[str, Any], paid_by: str
) -> None:
    """Pay a claim its approved payout and mark it decided."""
    conn.execute(
        insert(payments).values(
            claim_id=claim_id,
            amount=decision["payout"],
            paid_by=paid_by,
            paid_at=now(),
            signed_off_by=decision["signed_off_by"],
            signed_off_at=decision["signed_off_at"],
        )
    )
    set_claim(conn, claim_id, status="decided")


@router.post("/{claim_id}/payments", operation_id="pay_claim", dependencies=[AgentKey])
def pay_claim(claim_id: str, payment: Payment, conn: DB) -> dict[str, Any]:
    """Pay an approved claim its payout, up to the approval limit."""
    amount = round(payment.amount, 2)
    limit = approval_limit(conn)
    if amount > limit:
        raise HTTPException(
            403, f"A payment over {limit:,.2f} is paid by a handler's sign-off"
        )
    claim = get_claim(claim_id, conn)
    decision = claim["decision"]
    if decision is None or decision["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} is not approved")
    if amount != decision["payout"]:
        raise HTTPException(
            409, f"The amount must be the approved payout of {decision['payout']:.2f}"
        )
    if claim["payment"] is not None:
        return claim
    if decision["payout"] > decision["approval_limit"]:
        raise HTTPException(
            409,
            f"A payout over {decision['approval_limit']:,.2f} is paid by a "
            "handler's sign-off",
        )
    record_payment(conn, claim_id, decision, AGENT_NAME)
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(
    claim_id: str, handler: Approver, conn: DB, background: BackgroundTasks
) -> dict[str, Any]:
    """Sign off an approved payout over the limit as the signed-in handler, which
    pays it, and tell the agent so its thread can finish; an evaluation's copy is
    never signed off."""
    require_status(conn, claim_id, "awaiting_signoff")
    if get_claim(claim_id, conn)["evaluation_id"] is not None:
        raise HTTPException(409, f"Claim {claim_id} is an evaluation's copy")
    conn.execute(
        update(decisions)
        .where(decisions.c.claim_id == claim_id)
        .values(signed_off_by=handler["handler_id"], signed_off_at=now())
    )
    decision = get_claim(claim_id, conn)["decision"]
    record_payment(conn, claim_id, decision, handler["name"])
    conn.commit()
    background.add_task(agent_service.resume, claim_id)
    return get_claim(claim_id, conn)
