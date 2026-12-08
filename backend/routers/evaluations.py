"""Evaluations started on the Scoreboard, and every evaluation's scores."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from backend import agent_service
from backend.auth import AgentKey, Handler
from backend.db import DB
from backend.evaluation_records import create_copies, scored
from backend.run_records import create_run
from backend.schemas import EvaluationCreate, EvaluationStart
from backend.tables import runs
from backend.version_records import current_version

router = APIRouter(prefix="/api/evaluations")


@router.post(
    "/start",
    status_code=202,
    operation_id="start_evaluation",
    dependencies=[Handler],
)
def start_evaluation(start: EvaluationStart) -> dict[str, str]:
    """Ask the agent's service to start an evaluation with N claim agents at once,
    on a labelled set, whole or only its tiny claims."""
    agent_service.start_evaluation(start.concurrency, start.eval_set, start.tiny)
    return {"status": "accepted"}


@router.post("", operation_id="create_evaluation", dependencies=[AgentKey])
def create_evaluation(start: EvaluationCreate, conn: DB) -> dict[str, Any]:
    """Create an evaluation and copy its claims, which never show in the queue."""
    run_id = create_run(
        conn,
        kind="evaluation",
        version=current_version(conn),
        round_id=None,
        **start.model_dump(),
    )
    create_copies(conn, run_id, start.eval_set, start.tiny)
    conn.commit()
    return scored(conn, run_id)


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
