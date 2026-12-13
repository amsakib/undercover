"""The stops that handlers ask for, of a claim or of the dispatch it's in, and whether
an agent is working a claim, so that it has to be told.

An agent asks whether to stop before each of its model calls. Until it does, a stop of
a claim's own waits here as a row, and a dispatch's as the reason on its run.
"""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, and_, delete, insert, select

from backend.clock import heard_recently, now
from backend.tables import claim_stops, claims, handlers, run_claims, runs


def stopped_by(handler: dict[str, Any]) -> str:
    """The reason on what a handler stopped."""
    return f"Stopped by {handler['name']}"


def being_resumed(status: str, resume_heard_at: str | None) -> bool:
    """Whether a claim in progress is held by the agent's resume, so a dispatch
    leaves it alone."""
    return status == "in_progress" and heard_recently(resume_heard_at)


def ask_to_stop(conn: Connection, claim_id: str, handler_id: str) -> None:
    """Record that a handler asked for work on a claim to stop, in place of any
    earlier asking."""
    clear_stop(conn, claim_id)
    conn.execute(
        insert(claim_stops).values(
            claim_id=claim_id, asked_by=handler_id, asked_at=now()
        )
    )


def clear_stop(conn: Connection, claim_id: str) -> None:
    """Forget a stop asked of a claim, once it has taken effect or come too late."""
    conn.execute(delete(claim_stops).where(claim_stops.c.claim_id == claim_id))


def dispatch_stops(conn: Connection, claim_ids: list[str]) -> dict[str, str]:
    """The reason to stop on each of these claims that is in a dispatch being stopped,
    but for one that's being resumed by itself."""
    rows = conn.execute(
        select(
            claims.c.claim_id,
            claims.c.status,
            claims.c.resume_heard_at,
            runs.c.stop_reason,
        )
        .join(run_claims, run_claims.c.claim_id == claims.c.claim_id)
        .join(runs, runs.c.run_id == run_claims.c.run_id)
        .where(
            claims.c.claim_id.in_(claim_ids),
            runs.c.status == "running",
            runs.c.stop_reason.is_not(None),
        )
    )
    return {
        row.claim_id: row.stop_reason
        for row in rows
        if not being_resumed(row.status, row.resume_heard_at)
    }


def refuse_while_stopping(conn: Connection, claim_id: str) -> None:
    """A 409 for a claim of a dispatch that's being stopped, so that none of its claims
    starts."""
    reason = dispatch_stops(conn, [claim_id]).get(claim_id)
    if reason:
        raise HTTPException(409, f"Claim {claim_id} isn't started: {reason}")


def stops_asked(conn: Connection, claim_ids: list[str]) -> dict[str, str]:
    """The reason to stop on each of these claims that a handler asked to stop, by
    itself or with its dispatch."""
    rows = conn.execute(
        select(claim_stops.c.claim_id, handlers.c.data)
        .join(handlers, handlers.c.handler_id == claim_stops.c.asked_by)
        .where(claim_stops.c.claim_id.in_(claim_ids))
    )
    own = {row.claim_id: stopped_by(row.data) for row in rows}
    return dispatch_stops(conn, claim_ids) | own


def being_worked(conn: Connection, claim_ids: list[str]) -> set[str]:
    """Those of these claims in progress that an agent is on, going by what the app
    last heard: one it's resuming, or one in a run that's going."""
    rows = conn.execute(
        select(claims.c.claim_id, claims.c.resume_heard_at, runs.c.heard_at)
        .outerjoin(run_claims, run_claims.c.claim_id == claims.c.claim_id)
        .outerjoin(
            runs, and_(runs.c.run_id == run_claims.c.run_id, runs.c.status == "running")
        )
        .where(claims.c.claim_id.in_(claim_ids), claims.c.status == "in_progress")
    )
    return {
        row.claim_id
        for row in rows
        if heard_recently(row.resume_heard_at) or heard_recently(row.heard_at)
    }


def stopping(conn: Connection, claim_ids: list[str]) -> set[str]:
    """Those of these claims that an agent is on and has been asked to stop."""
    worked = being_worked(conn, claim_ids)
    return worked & stops_asked(conn, list(worked)).keys() if worked else worked
