"""Evaluations started on the Performance page, and every evaluation's scores."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from backend.auth import Handler
from backend.db import DB
from backend.evaluation_records import create_evaluation, scored
from backend.schemas import EvaluationStart
from backend.tables import runs
from backend.version_records import current_version
from backend.work_records import make_way, send_run

router = APIRouter(prefix="/api/evaluations")


@router.post(
    "/start",
    status_code=202,
    operation_id="start_evaluation",
    dependencies=[Handler],
)
def start_evaluation(start: EvaluationStart, conn: DB) -> dict[str, Any]:
    """Start an evaluation with N claim agents at once, on a labelled set, whole or
    only its tiny claims, unless something is going, and say which run it is."""
    make_way(conn)
    run_id = create_evaluation(conn, current_version(conn), start, None)
    conn.commit()
    send_run(conn, run_id)
    return {"status": "accepted", "run_id": run_id}


@router.get("", operation_id="list_evaluations", dependencies=[Handler])
def list_evaluations(conn: DB) -> list[dict[str, Any]]:
    """List every evaluation, newest first, with its settings, status and measures."""
    run_ids = conn.scalars(
        select(runs.c.run_id)
        .where(runs.c.kind == "evaluation")
        .order_by(runs.c.run_id.desc())
    )
    return [
        {k: v for k, v in scored(conn, run_id).items() if k != "claims"}
        for run_id in run_ids
    ]


@router.get("/{run_id}", operation_id="get_evaluation", dependencies=[Handler])
def get_evaluation(run_id: int, conn: DB) -> dict[str, Any]:
    """Get one evaluation with each claim: the handler's decision and payout beside
    the agent's, with its reasons, cost and time."""
    return scored(conn, run_id)
