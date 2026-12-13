"""Dispatches: starting, stopping and resuming one, and what every run of the
dispatcher shares: reading, finishing and stopping a run, the agent's word that it's
going, and the settings for starting one."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, func, select, update

from backend.auth import AgentKey, AgentOrHandler, Handler, SignedIn
from backend.clock import heard_recently, now
from backend.db import DB
from backend.evaluation_records import grade_evaluation
from backend.run_records import (
    ask_run_to_stop,
    claims_to_work,
    create_dispatch,
    end_run,
    let_go,
    run_record,
    run_row,
    stop_run,
)
from backend.schemas import (
    DEFAULT_CONCURRENCY,
    DEFAULT_MAX_CLAIMS,
    MAX_CONCURRENCY,
    DispatchStart,
    Failure,
)
from backend.stop_records import stopped_by
from backend.tables import runs
from backend.work_records import make_way, send_run

CUT_SHORT = "Its round stopped or spent its limit before every claim was worked"

router = APIRouter(prefix="/api")


def latest_dispatch(conn: Connection) -> int | None:
    """The latest dispatch's id, or None before the first."""
    return conn.scalar(select(func.max(runs.c.run_id)).where(runs.c.kind == "dispatch"))


def launch(conn: Connection, concurrency: int, claim_ids: list[str]) -> dict[str, Any]:
    """Create a dispatch of these claims, have the agent work it, and say which run
    it is."""
    run_id = create_dispatch(conn, concurrency, claim_ids)
    conn.commit()
    send_run(conn, run_id)
    return {"status": "accepted", "run_id": run_id}


@router.post(
    "/dispatches/start",
    status_code=202,
    operation_id="start_dispatch",
    dependencies=[Handler],
)
def start_dispatch(start: DispatchStart, conn: DB) -> dict[str, Any]:
    """Start a dispatch of at most max_claims claims, or of every claim with null,
    with N claim agents at once, unless something is going, and say which run it
    is."""
    make_way(conn)
    return launch(conn, start.concurrency, claims_to_work(conn, start.max_claims))


@router.post("/dispatches/{run_id}/stop", operation_id="stop_dispatch")
def stop_dispatch(run_id: int, handler: SignedIn, conn: DB) -> dict[str, Any]:
    """Stop a running dispatch, as the signed-in handler: it starts no more claims, and
    ends once the agent has let go of those it's on, or at once when the agent has gone
    quiet."""
    run = run_row(conn, run_id)
    if run["kind"] != "dispatch":
        raise HTTPException(409, f"Run {run_id} is not a dispatch")
    reason = stopped_by(handler)
    ask_run_to_stop(conn, run_id, reason)
    if not heard_recently(run["heard_at"]):
        end_run(conn, run_id, reason)
    conn.commit()
    return run_record(conn, run_id)


@router.post(
    "/dispatches/{run_id}/resume",
    status_code=202,
    operation_id="resume_dispatch",
    dependencies=[Handler],
)
def resume_dispatch(run_id: int, conn: DB) -> dict[str, Any]:
    """Start a dispatch of the claims the latest one left unfinished, with as many
    claim agents at once, unless something is going, and say which run it is."""
    make_way(conn)
    if run_id != latest_dispatch(conn):
        raise HTTPException(409, f"Run {run_id} is not the latest dispatch")
    run = run_record(conn, run_id)
    if not run["unfinished"]:
        raise HTTPException(409, f"Dispatch {run_id} has no claims left to work")
    return launch(conn, run["concurrency"], run["unfinished"])


@router.get(
    "/dispatches/latest", operation_id="get_latest_dispatch", dependencies=[Handler]
)
def get_latest_dispatch(conn: DB) -> dict[str, Any] | None:
    """Get the latest dispatch with its claims and summary, or null before the
    first."""
    run_id = latest_dispatch(conn)
    return None if run_id is None else run_record(conn, run_id)


@router.get("/runs/settings", operation_id="get_run_settings", dependencies=[Handler])
def get_run_settings() -> dict[str, int]:
    """Get the most claim agents a run may have at once, the default, and how many
    claims a dispatch works by default."""
    return {
        "max_concurrency": MAX_CONCURRENCY,
        "default_concurrency": DEFAULT_CONCURRENCY,
        "default_max_claims": DEFAULT_MAX_CLAIMS,
    }


@router.get("/runs/{run_id}", operation_id="get_run", dependencies=[AgentOrHandler])
def get_run(run_id: int, conn: DB) -> dict[str, Any]:
    """Get one run with its claims, its model cost and time, and its summary."""
    return run_record(conn, run_id)


@router.post(
    "/runs/{run_id}/heartbeat",
    operation_id="record_run_heartbeat",
    dependencies=[AgentKey],
)
def record_run_heartbeat(run_id: int, conn: DB) -> dict[str, str]:
    """Record that the agent is still working on a run that is running."""
    heard = conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id, runs.c.status == "running")
        .values(heard_at=now())
    )
    if not heard.rowcount:
        status = run_row(conn, run_id)["status"]
        raise HTTPException(409, f"Run {run_id} is {status}")
    conn.commit()
    return {"status": "recorded"}


@router.post("/runs/{run_id}/fail", operation_id="fail_run", dependencies=[AgentKey])
def fail_run(run_id: int, failure: Failure, conn: DB) -> dict[str, Any]:
    """Stop a run the agent couldn't finish, with the reason."""
    end_run(conn, run_id, failure.reason)
    conn.commit()
    return run_record(conn, run_id)


@router.post(
    "/runs/{run_id}/finish", operation_id="finish_run", dependencies=[AgentKey]
)
def finish_run(run_id: int, conn: DB) -> dict[str, Any]:
    """Close a run once the dispatcher has worked every one of its claims, grading
    an evaluation's explanations; one already stopped stays stopped, and so does a
    round's evaluation with claims never started, cut short by its round. A dispatch
    being stopped ends as stopped unless every claim was finished anyway."""
    run = run_record(conn, run_id)
    let_go(conn, run_id)
    if run["round_id"] is not None and any(
        c["status"] == "waiting" for c in run["claims"]
    ):
        stop_run(conn, run_id, CUT_SHORT)
    if run["stop_reason"] and run["unfinished"]:
        stop_run(conn, run_id, run["stop_reason"])
    finished = conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id, runs.c.status == "running")
        .values(status="finished", finished_at=now(), stop_reason=None)
    )
    if finished.rowcount and run["kind"] == "evaluation":
        grade_evaluation(conn, run_id)
    conn.commit()
    return run_record(conn, run_id)
