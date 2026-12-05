"""Evaluations: the dispatcher works copies of a labelled set, and the backend
scores them against the handlers' decisions from its own records."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Connection, insert, select

from backend import agent_service
from backend.auth import signed_in
from backend.db import DB
from backend.run_records import add_claims, create_run, run_record
from backend.schemas import EvalSet, EvaluationCreate, EvaluationStart
from backend.scoring import agent_answer, is_right, measures, mistake_cost
from backend.tables import answer_key, claims, held_out_claims, runs

router = APIRouter(prefix="/api/evaluations")


def originals(conn: Connection, eval_set: EvalSet) -> dict[str, Any]:
    """The records of a labelled set's claims: the queue's, or the held-out ones."""
    if eval_set == "evaluation":
        query = select(claims.c.claim_id, claims.c.data).where(
            claims.c.evaluation_id.is_(None)
        )
    else:
        query = select(held_out_claims.c.claim_id, held_out_claims.c.data)
    return {row.claim_id: row.data for row in conn.execute(query)}


def copy_claims(conn: Connection, run_id: int, start: EvaluationCreate) -> list[str]:
    """Copy the set's claims, whole or only its tiny ones, with new ids, such as
    E7-CLM-1101, written into their records too."""
    query = select(answer_key.c.claim_id).where(answer_key.c.eval_set == start.eval_set)
    if start.tiny:
        query = query.where(answer_key.c.tiny)
    labelled = conn.scalars(query.order_by(answer_key.c.position)).all()
    records = originals(conn, start.eval_set)
    copy_ids = [f"E{run_id}-{claim_id}" for claim_id in labelled]
    conn.execute(
        insert(claims),
        [
            {
                "claim_id": copy_id,
                "position": i,
                "status": "waiting",
                "attempts": 0,
                "customer_id": records[claim_id]["customer_id"],
                "thread_id": None,
                "evaluation_id": run_id,
                "copy_of": claim_id,
                "data": {**records[claim_id], "claim_id": copy_id},
            }
            for i, (claim_id, copy_id) in enumerate(
                zip(labelled, copy_ids, strict=True)
            )
        ],
    )
    return copy_ids


def scored(conn: Connection, run_id: int) -> dict[str, Any]:
    """One evaluation with each claim scored against the handler's decision, and
    the run's measures."""
    record = run_record(conn, run_id)
    if record["kind"] != "evaluation":
        raise HTTPException(404, f"No evaluation {run_id}")
    expected = {
        row.claim_id: row
        for row in conn.execute(
            select(answer_key).where(answer_key.c.eval_set == record["eval_set"])
        )
    }
    copy_of = {
        row.claim_id: row.copy_of
        for row in conn.execute(
            select(claims.c.claim_id, claims.c.copy_of).where(
                claims.c.evaluation_id == run_id
            )
        )
    }
    rows = []
    for claim in record["claims"]:
        handler = expected[copy_of[claim["claim_id"]]]
        answer = agent_answer(claim["decision"])
        decided = {"decision": handler.decision, "payout": handler.payout}
        rows.append(
            {
                **claim,
                "copy_of": handler.claim_id,
                "agent": answer,
                "handler": {**decided, "reason": handler.reason},
                "right": is_right(answer, decided),
                "mistake_cost": mistake_cost(answer, decided),
            }
        )
    return {**record, "claims": rows, "measures": measures(rows, record["seconds"])}


@router.post(
    "/start",
    status_code=202,
    operation_id="start_evaluation",
    dependencies=[Depends(signed_in)],
)
def start_evaluation(start: EvaluationStart) -> dict[str, str]:
    """Ask the agent's service to start an evaluation with N claim agents at once,
    on a labelled set, whole or only its tiny claims."""
    agent_service.start_evaluation(start.concurrency, start.eval_set, start.tiny)
    return {"status": "accepted"}


@router.post("", operation_id="create_evaluation")
def create_evaluation(start: EvaluationCreate, conn: DB) -> dict[str, Any]:
    """Create an evaluation and copy its claims, which never show in the queue."""
    run_id = create_run(conn, kind="evaluation", **start.model_dump())
    add_claims(conn, run_id, copy_claims(conn, run_id, start))
    conn.commit()
    return scored(conn, run_id)


@router.get("", operation_id="list_evaluations")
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


@router.get("/{run_id}", operation_id="get_evaluation")
def get_evaluation(run_id: int, conn: DB) -> dict[str, Any]:
    """Get one evaluation with each claim: the handler's decision and payout beside
    the agent's, with its reasons, cost and time."""
    return scored(conn, run_id)
