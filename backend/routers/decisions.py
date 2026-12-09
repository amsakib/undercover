"""The decision on a claim, its payment, and a handler's sign-off."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import Connection, insert, update

from backend import agent_service
from backend.auth import AgentKey, Approver
from backend.business_settings import approval_limit
from backend.claim_records import claim_record, require_status, set_claim
from backend.clock import now
from backend.db import DB
from backend.schemas import Decision, Hold, Payment
from backend.tables import decisions, payments

AGENT_NAME = "UnderCover Agent"

router = APIRouter(prefix="/api/claims")


@router.post(
    "/{claim_id}/decision", operation_id="record_decision", dependencies=[AgentKey]
)
def record_decision(claim_id: str, decision: Decision, conn: DB) -> dict[str, Any]:
    """Record the decision on a claim in progress; a repeat of it is done."""
    payout = round(decision.payout, 2)
    recorded = claim_record(conn, claim_id)["decision"]
    if recorded is not None:
        if (recorded["decision"], recorded["payout"]) == (decision.decision, payout):
            return claim_record(conn, claim_id)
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
    return claim_record(conn, claim_id)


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
    require_status(conn, claim_id, "awaiting_signoff")
    if claim_record(conn, claim_id)["evaluation_id"] is not None:
        raise HTTPException(409, f"Claim {claim_id} is an evaluation's copy")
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
