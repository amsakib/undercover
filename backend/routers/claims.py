"""The claims queue and each claim's lifecycle: start, steps, release, decision,
payment and sign-off."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import Connection, Row, insert, select, update

from backend import agent
from backend.db import DB, fetch, now, setting
from backend.schemas import ClaimStart, Decision, Payment, Release, SignOff, Step
from backend.tables import claims, customers, decisions, handlers, payments, steps

MAX_ATTEMPTS = 2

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


def approval_limit(conn: Connection) -> float:
    """Return the payout above which a handler must sign off."""
    return setting(conn, "company")["payout_approval_limit"]


@router.get("", operation_id="list_claims")
def list_claims(conn: DB) -> list[dict[str, Any]]:
    """List the claims queue in order: each claim's status, the customer's name
    for the handlers, and the decision once there is one."""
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


@router.get("/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: DB) -> dict[str, Any]:
    """Get one claim in full, with its decision and payment if any."""
    claim = fetch(conn, claims, claim_id)
    decision = conn.execute(
        select(decisions).where(decisions.c.claim_id == claim_id)
    ).first()
    payment = conn.execute(
        select(payments).where(payments.c.claim_id == claim_id)
    ).first()
    row = claim_row(conn, claim_id)
    return {
        **claim,
        "status": row.status,
        "attempts": row.attempts,
        "thread_id": row.thread_id,
        "decision": without_id(decision),
        "payment": without_id(payment),
    }


def without_id(row: Row[*tuple[Any, ...]] | None) -> dict[str, Any] | None:
    """A decision or payment as a dict, without the claim id it belongs to."""
    if row is None:
        return None
    return {k: v for k, v in row._mapping.items() if k != "claim_id"}


@router.post("/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, start: ClaimStart, conn: DB) -> dict[str, Any]:
    """Start work on a waiting claim on a new thread of the agent's."""
    require_status(conn, claim_id, "waiting")
    set_claim(conn, claim_id, status="in_progress", thread_id=start.thread_id)
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, release: Release, conn: DB) -> dict[str, Any]:
    """Put a claim that failed before its decision back in the queue."""
    require_status(conn, claim_id, "in_progress")
    if get_claim(claim_id, conn)["decision"] is not None:
        raise HTTPException(409, f"Claim {claim_id} has a decision")
    attempts = claim_row(conn, claim_id).attempts + release.counts_as_attempt
    status = "needs_handler" if attempts >= MAX_ATTEMPTS else "waiting"
    set_claim(conn, claim_id, status=status, attempts=attempts)
    add_step(conn, claim_id, "error", release.reason)
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, step: Step, conn: DB) -> dict[str, str]:
    """Record one step of the agent's work on a claim."""
    claim_row(conn, claim_id)
    add_step(conn, claim_id, step.kind, step.text)
    conn.commit()
    return {"status": "recorded"}


@router.get("/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, conn: DB) -> list[dict[str, Any]]:
    """List the steps of the agent's work on a claim, in order."""
    claim_row(conn, claim_id)
    rows = conn.execute(
        select(steps.c.step_id, steps.c.kind, steps.c.text, steps.c.at)
        .where(steps.c.claim_id == claim_id)
        .order_by(steps.c.step_id)
    )
    return [dict(row._mapping) for row in rows]


@router.post("/{claim_id}/decision", operation_id="record_decision")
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
    conn.execute(
        insert(decisions).values(
            claim_id=claim_id,
            decision=decision.decision,
            payout=payout,
            reasons=decision.reasons,
            policy_section=decision.policy_section,
            decided_at=now(),
        )
    )
    if decision.decision != "approve":
        set_claim(conn, claim_id, status="decided")
    elif payout > approval_limit(conn):
        set_claim(conn, claim_id, status="awaiting_signoff")
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/payments", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: Payment, conn: DB) -> dict[str, Any]:
    """Pay an approved claim its payout, once any sign-off it needs is given."""
    claim = get_claim(claim_id, conn)
    decision = claim["decision"]
    amount = round(payment.amount, 2)
    if decision is None or decision["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} is not approved")
    if amount != decision["payout"]:
        raise HTTPException(
            409, f"The amount must be the approved payout of {decision['payout']:.2f}"
        )
    if claim["payment"] is not None:
        return claim
    if decision["payout"] > approval_limit(conn) and not decision["signed_off_by"]:
        raise HTTPException(
            409,
            f"A payout over {approval_limit(conn):,.2f} waits for a handler's sign-off",
        )
    conn.execute(
        insert(payments).values(
            claim_id=claim_id,
            amount=amount,
            paid_by="UnderCover Agent",
            paid_at=now(),
            signed_off_by=decision["signed_off_by"],
            signed_off_at=decision["signed_off_at"],
        )
    )
    set_claim(conn, claim_id, status="decided")
    conn.commit()
    return get_claim(claim_id, conn)


@router.post("/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(
    claim_id: str, sign: SignOff, conn: DB, background: BackgroundTasks
) -> dict[str, Any]:
    """Sign off an approved payout over the limit, so the agent can pay it."""
    require_status(conn, claim_id, "awaiting_signoff")
    fetch(conn, handlers, sign.handler_id)
    conn.execute(
        update(decisions)
        .where(decisions.c.claim_id == claim_id)
        .values(signed_off_by=sign.handler_id, signed_off_at=now())
    )
    set_claim(conn, claim_id, status="in_progress")
    conn.commit()
    background.add_task(agent.resume, claim_id)
    return get_claim(claim_id, conn)
