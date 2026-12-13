"""The one piece of the agent's work that goes at a time: a dispatch, an evaluation,
or a round of improvement while it works, which is while it has no proposal waiting
for a handler. Every start goes through here.

The app writes what it starts, commits, and then asks the agent to work it. Work the
agent has gone quiet on counts as stopped, and makes way for the next start.
"""

from fastapi import HTTPException
from sqlalchemy import Connection, select, update

from backend import agent_service
from backend.clock import heard_recently, now
from backend.round_records import WORKING, stop_round
from backend.run_records import end_run, settle_stops, stop_run
from backend.tables import claim_stops, rounds, runs, work_lock

QUIET = "The agent stopped answering"
RUNNING = {
    "dispatch": "A dispatch is running",
    "evaluation": "An evaluation is running",
}


def make_way(conn: Connection) -> None:
    """Hold the lock on starting work until the transaction ends, stop the work the
    agent has gone quiet on, and refuse with a 409 that names what's still going. With
    nothing going, the stops left waiting take effect."""
    conn.execute(update(work_lock).values(taken_at=now()))
    for run in conn.execute(
        select(runs.c.run_id, runs.c.kind, runs.c.heard_at).where(
            runs.c.status == "running", runs.c.round_id.is_(None)
        )
    ).all():
        if heard_recently(run.heard_at):
            raise HTTPException(409, RUNNING[run.kind])
        end_run(conn, run.run_id, QUIET)
    for working in conn.execute(
        select(rounds.c.round_id, rounds.c.heard_at).where(rounds.c.stage.in_(WORKING))
    ).all():
        if heard_recently(working.heard_at):
            raise HTTPException(409, f"Round {working.round_id} is running")
        stop_round(conn, working.round_id, QUIET)
    settle_stops(conn, list(conn.scalars(select(claim_stops.c.claim_id))))


def send_run(conn: Connection, run_id: int) -> None:
    """Ask the agent to work a run just created, and stop the run with the reason if
    the agent doesn't take it."""

    def undo(reason: str) -> None:
        stop_run(conn, run_id, reason)
        conn.commit()

    agent_service.work_run(run_id, undo)
