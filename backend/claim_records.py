"""Reading and changing one claim's record: its status, its steps, and the
claim in full with its decision and payment."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Label, Row, Table, insert, select, update

from backend.clock import now
from backend.tables import claims, decisions, payments, steps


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


def claim_record(conn: Connection, claim_id: str) -> dict[str, Any]:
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
