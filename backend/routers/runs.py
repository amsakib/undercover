"""Runs of the queue: each run's cap, to-do list, status and summary."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Connection, func, insert, select, update

from backend.db import DB, now
from backend.schemas import RunFinish, RunStart, Todo
from backend.tables import runs

router = APIRouter(prefix="/api/runs")


def run_record(conn: Connection, run_id: int) -> dict[str, Any]:
    """Return one run with its to-do list, or raise a 404."""
    row = conn.execute(select(runs).where(runs.c.run_id == run_id)).first()
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return dict(row._mapping)


@router.post("", operation_id="start_run")
def start_run(start: RunStart, conn: DB) -> dict[str, Any]:
    """Start a run of the queue, capped at a number of claims."""
    run_id = conn.execute(
        insert(runs)
        .values(
            claim_limit=start.claim_limit,
            status="running",
            todos=[],
            summary="",
            started_at=now(),
        )
        .returning(runs.c.run_id)
    ).scalar_one()
    conn.commit()
    return run_record(conn, run_id)


@router.get("/latest", operation_id="get_latest_run")
def get_latest_run(conn: DB) -> dict[str, Any] | None:
    """Get the most recent run with its to-do list, or null before the first."""
    run_id = conn.scalar(select(func.max(runs.c.run_id)))
    return None if run_id is None else run_record(conn, run_id)


@router.get("/{run_id}", operation_id="get_run")
def get_run(run_id: int, conn: DB) -> dict[str, Any]:
    """Get one run with its to-do list."""
    return run_record(conn, run_id)


@router.put("/{run_id}/todos", operation_id="update_todos")
def update_todos(run_id: int, todos: list[Todo], conn: DB) -> dict[str, Any]:
    """Replace a run's to-do list."""
    run_record(conn, run_id)
    conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id)
        .values(todos=[t.model_dump() for t in todos])
    )
    conn.commit()
    return run_record(conn, run_id)


@router.post("/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, finish: RunFinish, conn: DB) -> dict[str, Any]:
    """Finish a run with a summary for the handlers."""
    run_record(conn, run_id)
    conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id)
        .values(status="finished", summary=finish.summary, finished_at=now())
    )
    conn.commit()
    return run_record(conn, run_id)
