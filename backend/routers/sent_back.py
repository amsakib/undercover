"""A decision sent back: a handler sends it back with a note. The agent takes the
claim once, in a resume or in a dispatch, as it takes one that was stopped, and says
when its resume is still going."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import delete, insert

from backend import agent_service
from backend.auth import AgentKey, Approver
from backend.claim_records import (
    add_step,
    claim_record,
    claim_row,
    move_claim,
    refuse_a_copy,
    set_claim,
)
from backend.clock import now
from backend.db import DB
from backend.schemas import SendBack, Take
from backend.stop_records import clear_stop, refuse_while_stopping
from backend.tables import calculations, decisions, sent_back_decisions

router = APIRouter(prefix="/api/claims")


@router.post("/{claim_id}/send-back", operation_id="send_back_claim")
def send_back_claim(
    claim_id: str,
    send_back: SendBack,
    handler: Approver,
    conn: DB,
    background: BackgroundTasks,
) -> dict[str, Any]:
    """Send a decision waiting for sign-off back to the agent with a note, as the
    signed-in handler; an evaluation's copy is never sent back."""
    refuse_a_copy(conn, claim_id)
    move_claim(conn, claim_id, "awaiting_signoff", status="sent_back")
    claim = claim_record(conn, claim_id)
    conn.execute(
        insert(sent_back_decisions).values(
            claim_id=claim_id,
            decision=claim["decision"],
            note=send_back.note,
            sent_back_by=handler["handler_id"],
            sent_back_at=now(),
        )
    )
    conn.execute(delete(decisions).where(decisions.c.claim_id == claim_id))
    conn.execute(
        delete(calculations).where(
            calculations.c.claim_id == claim_id,
            calculations.c.attempt == claim["attempts"],
        )
    )
    add_step(
        conn,
        claim_id,
        "sent_back",
        send_back.note,
        {"sent_back_by": handler["name"]},
    )
    conn.commit()
    background.add_task(agent_service.resume, claim_id)
    return claim_record(conn, claim_id)


@router.post("/{claim_id}/take", operation_id="take_claim", dependencies=[AgentKey])
def take_claim(claim_id: str, take: Take, conn: DB) -> dict[str, Any]:
    """Take a sent-back or a stopped claim for work, which only the first caller gets.
    A resume then holds it while the agent says it is going; a dispatch leaves it to
    its run, and takes none while it's being stopped."""
    if take.taken_by == "dispatch":
        refuse_while_stopping(conn, claim_id)
    heard = now() if take.taken_by == "resume" else None
    stopped = claim_row(conn, claim_id).status == "stopped"
    found = "stopped" if stopped else "sent_back"
    move_claim(conn, claim_id, found, status="in_progress", resume_heard_at=heard)
    clear_stop(conn, claim_id)
    conn.commit()
    return claim_record(conn, claim_id)


@router.post(
    "/{claim_id}/heartbeat",
    operation_id="record_claim_heartbeat",
    dependencies=[AgentKey],
)
def record_claim_heartbeat(claim_id: str, conn: DB) -> dict[str, str]:
    """Record that the agent is still working a claim it resumed."""
    claim_row(conn, claim_id)
    set_claim(conn, claim_id, resume_heard_at=now())
    conn.commit()
    return {"status": "recorded"}
