"""What the agent's work on each claim has come to: whether it's working now, and the
time and model cost so far."""

from typing import Any

from sqlalchemy import Connection, delete, func, insert, select

from backend.clock import now
from backend.tables import claims, model_calls, work_periods, work_started


def forget_start(conn: Connection, claim_id: str) -> None:
    """Forget when the agent started on a claim, once it's done or starts again."""
    conn.execute(delete(work_started).where(work_started.c.claim_id == claim_id))


def record_start(conn: Connection, claim_id: str) -> None:
    """Record that the agent starts on a claim now, in place of an earlier start that
    a crash left behind."""
    forget_start(conn, claim_id)
    conn.execute(insert(work_started).values(claim_id=claim_id, started_at=now()))


def working_since(conn: Connection, claim_ids: list[str]) -> dict[str, str]:
    """When the agent started on each of these claims that is in progress."""
    rows = conn.execute(
        select(work_started.c.claim_id, work_started.c.started_at)
        .join(claims, claims.c.claim_id == work_started.c.claim_id)
        .where(claims.c.claim_id.in_(claim_ids), claims.c.status == "in_progress")
    )
    return {row.claim_id: row.started_at for row in rows}


def claim_work(conn: Connection, claim_id: str) -> dict[str, Any]:
    """When the agent started on a claim, if it's working now, with the time and model
    cost of all its work on the claim."""
    seconds = conn.scalar(
        select(func.sum(work_periods.c.seconds)).where(
            work_periods.c.claim_id == claim_id
        )
    )
    cost = conn.scalar(
        select(func.sum(model_calls.c.cost)).where(model_calls.c.claim_id == claim_id)
    )
    return {
        "working_since": working_since(conn, [claim_id]).get(claim_id),
        "seconds": seconds or 0.0,
        "cost": cost or 0.0,
    }
