"""Dispatches, and what every run of the dispatcher shares: reading, finishing and
stopping a run, and the settings for starting one."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select, update

from backend import agent_service
from backend.auth import AgentKey, Handler
from backend.claim_records import being_resumed
from backend.clock import now
from backend.db import DB
from backend.evaluation_records import grade_evaluation
from backend.run_records import add_claims, create_run, run_record, run_row
from backend.schemas import (
    DEFAULT_CONCURRENCY,
    MAX_CONCURRENCY,
    DispatchCreate,
    DispatchStart,
)
from backend.tables import claims, runs
from backend.version_records import current_version

WORKED = ("in_progress", "waiting", "sent_back")

router = APIRouter(prefix="/api")


@router.post(
    "/dispatches/start",
    status_code=202,
    operation_id="start_dispatch",
    dependencies=[Handler],
)
def start_dispatch(start: DispatchStart) -> dict[str, str]:
    """Ask the agent's service to start a dispatch with N claim agents at once."""
    agent_service.start_dispatch(start.concurrency)
    return {"status": "accepted"}


@router.post("/dispatches", operation_id="create_dispatch", dependencies=[AgentKey])
def create_dispatch(start: DispatchCreate, conn: DB) -> dict[str, Any]:
    """Create a dispatch of every claim in progress, sent back or waiting, oldest
    submitted first, leaving out those the agent is resuming."""
    rows = conn.execute(
        select(
            claims.c.claim_id,
            claims.c.status,
            claims.c.resume_heard_at,
            claims.c.data,
        )
        .where(claims.c.status.in_(WORKED), claims.c.evaluation_id.is_(None))
        .order_by(claims.c.position)
    )
    oldest_first = sorted(rows, key=lambda row: row.data["submitted_on"])
    run_id = create_run(
        conn,
        kind="dispatch",
        eval_set=None,
        tiny=False,
        version=current_version(conn),
        round_id=None,
        **start.model_dump(),
    )
    add_claims(
        conn,
        run_id,
        [
            row.claim_id
            for row in oldest_first
            if not being_resumed(row.status, row.resume_heard_at)
        ],
    )
    conn.commit()
    return run_record(conn, run_id)


@router.get(
    "/dispatches/latest", operation_id="get_latest_dispatch", dependencies=[Handler]
)
def get_latest_dispatch(conn: DB) -> dict[str, Any] | None:
    """Get the latest dispatch with its claims and summary, or null before the
    first."""
    run_id = conn.scalar(
        select(func.max(runs.c.run_id)).where(runs.c.kind == "dispatch")
    )
    return None if run_id is None else run_record(conn, run_id)


@router.get("/runs/settings", operation_id="get_run_settings", dependencies=[Handler])
def get_run_settings() -> dict[str, int]:
    """Get the most claim agents a run may have at once, and the default."""
    return {
        "max_concurrency": MAX_CONCURRENCY,
        "default_concurrency": DEFAULT_CONCURRENCY,
    }


@router.post("/runs/stop", operation_id="stop_runs", dependencies=[AgentKey])
def stop_runs(conn: DB) -> dict[str, int]:
    """Mark every run still running as stopped."""
    stopped = conn.execute(
        update(runs)
        .where(runs.c.status == "running")
        .values(status="stopped", finished_at=now())
    ).rowcount
    conn.commit()
    return {"stopped": stopped}


@router.get("/runs/{run_id}", operation_id="get_run", dependencies=[AgentKey])
def get_run(run_id: int, conn: DB) -> dict[str, Any]:
    """Get one run with its claims, its model cost and time, and its summary."""
    return run_record(conn, run_id)


@router.post(
    "/runs/{run_id}/finish", operation_id="finish_run", dependencies=[AgentKey]
)
def finish_run(run_id: int, conn: DB) -> dict[str, Any]:
    """Close a run once the dispatcher has worked every one of its claims, grading
    an evaluation's explanations; a round's evaluation with claims never
    started, cut short by its round, is stopped."""
    run = run_row(conn, run_id)
    never_started = run["round_id"] is not None and any(
        c["status"] == "waiting" for c in run_record(conn, run_id)["claims"]
    )
    status = "stopped" if never_started else "finished"
    conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id)
        .values(status=status, finished_at=now())
    )
    if status == "finished" and run["kind"] == "evaluation":
        grade_evaluation(conn, run_id)
    conn.commit()
    return run_record(conn, run_id)
