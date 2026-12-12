"""The decision on a claim with its complete record, its payment, a hold for a
sign-off, and a handler's sign-off."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import Connection, insert, select, update

from backend import agent_service, section14
from backend.auth import AgentKey, Approver
from backend.business_settings import approval_limit
from backend.claim_records import (
    claim_record,
    move_claim,
    require_status,
    set_claim,
)
from backend.clock import now
from backend.db import DB
from backend.documents import manual_version
from backend.schemas import Decision, Hold, Payment
from backend.tables import calculations, claims, decisions, payments

AGENT_NAME = "UnderCover Agent"

router = APIRouter(prefix="/api/claims")


def complete(decision: Decision) -> Decision:
    """A decision with everything claims manual section 14 asks of it, or a 422,
    before the claim is read."""
    missing = section14.missing_from(decision)
    if missing:
        raise HTTPException(422, section14.refusal(missing))
    return decision


def latest_calculation(conn: Connection, claim_id: str) -> dict[str, Any] | None:
    """The latest calculation for the claim's current attempt, if any."""
    row = conn.execute(
        select(calculations.c.calculation, calculations.c.payout)
        .join(claims, claims.c.claim_id == calculations.c.claim_id)
        .where(
            calculations.c.claim_id == claim_id,
            calculations.c.attempt == claims.c.attempts,
        )
    ).first()
    return dict(row._mapping) if row else None


def calculation_on_file(
    conn: Connection, claim_id: str, decision: Decision
) -> list[dict[str, Any]]:
    """An approval's calculation, line by line, or a 422 if the calculation on
    file for this attempt doesn't give its payout; none for a decline or a
    referral."""
    if decision.decision != "approve":
        return []
    calculation = latest_calculation(conn, claim_id)
    missing = section14.missing_calculation(decision, calculation)
    if missing:
        raise HTTPException(422, section14.refusal(missing))
    return calculation["calculation"] if calculation else []


@router.post(
    "/{claim_id}/decision", operation_id="record_decision", dependencies=[AgentKey]
)
def record_decision(
    claim_id: str, decision: Annotated[Decision, Depends(complete)], conn: DB
) -> dict[str, Any]:
    """Record the decision on a claim in progress with its complete record."""
    payout = round(decision.payout, 2)
    recorded = claim_record(conn, claim_id)["decision"]
    if recorded is not None:
        if (recorded["decision"], recorded["payout"]) == (decision.decision, payout):
            return claim_record(conn, claim_id)
        raise HTTPException(409, f"Claim {claim_id} is already decided")
    require_status(conn, claim_id, "in_progress")
    calculation = calculation_on_file(conn, claim_id, decision)
    limit = approval_limit(conn)
    conn.execute(
        insert(decisions).values(
            claim_id=claim_id,
            decision=decision.decision,
            payout=payout,
            calculation=calculation,
            section=decision.section,
            reason=decision.reason,
            decided_by=decision.decided_by,
            decided_at=now(),
            manual_version=manual_version(conn),
            approval_limit=limit,
        )
    )
    if decision.decision != "approve":
        set_claim(conn, claim_id, status="decided")
    elif payout > limit:
        set_claim(conn, claim_id, status="awaiting_signoff")
    conn.commit()
    return claim_record(conn, claim_id)


def record_payment(
    conn: Connection, claim_id: str, decision: dict[str, Any], paid_by: str
) -> None:
    """Pay a claim its approved payout."""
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


@router.post("/{claim_id}/payments", operation_id="pay_claim", dependencies=[AgentKey])
def pay_claim(claim_id: str, payment: Payment, conn: DB) -> dict[str, Any]:
    """Pay an approved claim its payout, up to the approval limit."""
    amount = round(payment.amount, 2)
    limit = approval_limit(conn)
    if amount > limit:
        raise HTTPException(
            403, f"A payment over {limit:,.2f} is paid by a handler's sign-off"
        )
    claim = claim_record(conn, claim_id)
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
    set_claim(conn, claim_id, status="decided")
    conn.commit()
    return claim_record(conn, claim_id)


@router.post(
    "/{claim_id}/hold", operation_id="hold_for_sign_off", dependencies=[AgentKey]
)
def hold_for_sign_off(claim_id: str, hold: Hold, conn: DB) -> dict[str, Any]:
    """Hold an approved, unpaid claim in progress for a handler's sign-off, with
    the reason its payment was refused."""
    require_status(conn, claim_id, "in_progress")
    claim = claim_record(conn, claim_id)
    if claim["decision"] is None or claim["decision"]["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} is not approved")
    conn.execute(
        update(decisions)
        .where(decisions.c.claim_id == claim_id)
        .values(hold_reason=hold.reason)
    )
    set_claim(conn, claim_id, status="awaiting_signoff")
    conn.commit()
    return claim_record(conn, claim_id)


@router.post("/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(
    claim_id: str, handler: Approver, conn: DB, background: BackgroundTasks
) -> dict[str, Any]:
    """Sign off an approved payout over the limit as the signed-in handler, which
    pays it, and tell the agent so its thread can finish; an evaluation's copy is
    never signed off."""
    if claim_record(conn, claim_id)["evaluation_id"] is not None:
        raise HTTPException(409, f"Claim {claim_id} is an evaluation's copy")
    move_claim(conn, claim_id, "awaiting_signoff", status="decided")
    conn.execute(
        update(decisions)
        .where(decisions.c.claim_id == claim_id)
        .values(signed_off_by=handler["handler_id"], signed_off_at=now())
    )
    decision = claim_record(conn, claim_id)["decision"]
    record_payment(conn, claim_id, decision, handler["name"])
    conn.commit()
    background.add_task(agent_service.resume, claim_id)
    return claim_record(conn, claim_id)
