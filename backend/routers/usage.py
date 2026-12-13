"""What the agent's work on each claim costs: its model calls and its time."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import insert

from backend.auth import AgentKey, Handler
from backend.clock import now
from backend.db import DB, fetch
from backend.schemas import ModelCall, WorkPeriod
from backend.tables import claims, model_calls, work_periods
from backend.usage_records import claim_work, forget_start, record_start

router = APIRouter(prefix="/api/claims")


@router.post(
    "/{claim_id}/model-calls",
    operation_id="record_model_call",
    dependencies=[AgentKey],
)
def record_model_call(claim_id: str, call: ModelCall, conn: DB) -> dict[str, str]:
    """Record one model call's tokens and cost, with the run it happened in."""
    fetch(conn, claims, claim_id)
    conn.execute(
        insert(model_calls).values(claim_id=claim_id, at=now(), **call.model_dump())
    )
    conn.commit()
    return {"status": "recorded"}


@router.post(
    "/{claim_id}/work-started",
    operation_id="record_work_started",
    dependencies=[AgentKey],
)
def record_work_started(claim_id: str, conn: DB) -> dict[str, str]:
    """Record that the agent starts working on a claim now."""
    fetch(conn, claims, claim_id)
    record_start(conn, claim_id)
    conn.commit()
    return {"status": "recorded"}


@router.post(
    "/{claim_id}/work-periods",
    operation_id="record_work_period",
    dependencies=[AgentKey],
)
def record_work_period(claim_id: str, period: WorkPeriod, conn: DB) -> dict[str, str]:
    """Record one finished stretch of the agent's work on a claim, with its run."""
    fetch(conn, claims, claim_id)
    forget_start(conn, claim_id)
    conn.execute(
        insert(work_periods).values(
            claim_id=claim_id,
            run_id=period.run_id,
            started_at=period.started_at.isoformat(),
            finished_at=period.finished_at.isoformat(),
            seconds=(period.finished_at - period.started_at).total_seconds(),
        )
    )
    conn.commit()
    return {"status": "recorded"}


@router.get("/{claim_id}/work", operation_id="get_claim_work", dependencies=[Handler])
def get_claim_work(claim_id: str, conn: DB) -> dict[str, Any]:
    """Get the agent's time and model cost on a claim, and since when it's working."""
    fetch(conn, claims, claim_id)
    return claim_work(conn, claim_id)
