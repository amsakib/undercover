"""Reading and changing claims' records: the queue, and one claim's status, its
steps, and the claim in full with its decision, its payment and the decisions sent
back."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Label, Row, Table, insert, select, update

from backend.clock import now
from backend.stop_records import being_resumed, clear_stop, stopping
from backend.tables import (
    claims,
    customers,
    decisions,
    payments,
    sent_back_decisions,
    steps,
)
from backend.version_records import handler_names

QUEUE_FIELDS = ("claim_id", "claim_type", "summary", "submitted_on", "amount_claimed")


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


def move_claim(conn: Connection, claim_id: str, current: str, **values: Any) -> None:
    """Change a claim that is in the given status, or raise a 409. Of two requests
    at the same moment, only one finds the claim in that status."""
    moved = conn.execute(
        update(claims)
        .where(claims.c.claim_id == claim_id, claims.c.status == current)
        .values(**values)
    ).rowcount
    if not moved:
        found = claim_row(conn, claim_id).status
        raise HTTPException(409, f"Claim {claim_id} is {found}, not {current}")


def set_claim(conn: Connection, claim_id: str, **values: Any) -> None:
    """Change a claim's status, attempts or thread."""
    conn.execute(update(claims).where(claims.c.claim_id == claim_id).values(**values))


def add_step(
    conn: Connection,
    claim_id: str,
    kind: str,
    text: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """Add one step to a claim's activity, with any detail the dashboard shows."""
    conn.execute(
        insert(steps).values(
            claim_id=claim_id, kind=kind, text=text, detail=detail, at=now()
        )
    )


def mark_stopped(conn: Connection, claim_id: str, reason: str) -> None:
    """Stop a claim in progress, so it waits until a handler has it resumed."""
    move_claim(conn, claim_id, "in_progress", status="stopped", resume_heard_at=None)
    clear_stop(conn, claim_id)
    add_step(conn, claim_id, "stopped", reason)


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


def sent_back(conn: Connection, claim_id: str) -> list[dict[str, Any]]:
    """The decisions on a claim that handlers sent back, oldest first, each whole
    with its note, who sent it back and when."""
    names = handler_names(conn)
    rows = conn.execute(
        select(sent_back_decisions)
        .where(sent_back_decisions.c.claim_id == claim_id)
        .order_by(sent_back_decisions.c.sent_back_id)
    )
    return [
        {**dict(row._mapping), "sent_back_by_name": names.get(row.sent_back_by)}
        for row in rows
    ]


def claim_record(conn: Connection, claim_id: str) -> dict[str, Any]:
    """Get one claim in full, with its decision and payment if any, and the
    decisions sent back."""
    row = conn.execute(
        select(
            claims.c.data,
            claims.c.status,
            claims.c.attempts,
            claims.c.thread_id,
            claims.c.evaluation_id,
            claims.c.resume_heard_at,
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
        "sent_back": sent_back(conn, claim_id),
        "being_resumed": being_resumed(row.status, row.resume_heard_at),
        "stopping": bool(stopping(conn, [claim_id])),
    }


def queue(conn: Connection, customer_id: str | None = None) -> list[dict[str, Any]]:
    """The claims queue in order, or one customer's claims in it, without
    evaluations' copies."""
    query = (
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
    if customer_id is not None:
        query = query.where(claims.c.customer_id == customer_id)
    rows = conn.execute(query).all()
    asked = stopping(conn, [row.data["claim_id"] for row in rows])
    return [
        {k: row.data[k] for k in QUEUE_FIELDS}
        | {
            "customer_name": row.customer["name"],
            "status": row.status,
            "attempts": row.attempts,
            "thread_id": row.thread_id,
            "stopping": row.data["claim_id"] in asked,
            "decision": (
                {"decision": row.decision, "payout": row.payout}
                if row.decision
                else None
            ),
        }
        for row in rows
    ]


def refuse_a_copy(conn: Connection, claim_id: str) -> None:
    """A 409 for an evaluation's copy, which no handler answers."""
    if claim_record(conn, claim_id)["evaluation_id"] is not None:
        raise HTTPException(409, f"Claim {claim_id} is an evaluation's copy")
