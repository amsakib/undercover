"""The records of the dispatcher's runs: each run's claims, with the cost and time
of the agent's work on them in that run, and a summary built from the records."""

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, func, insert, select

from backend.clock import now
from backend.tables import (
    claims,
    decisions,
    model_calls,
    run_claims,
    runs,
    work_periods,
)


def create_run(conn: Connection, **values: Any) -> int:
    """Create a running run of the given kind and settings."""
    return conn.execute(
        insert(runs)
        .values(status="running", started_at=now(), finished_at=None, **values)
        .returning(runs.c.run_id)
    ).scalar_one()


def add_claims(conn: Connection, run_id: int, claim_ids: list[str]) -> None:
    """Record a run's claims, in the order its dispatcher sends them."""
    if claim_ids:
        conn.execute(
            insert(run_claims),
            [
                {"run_id": run_id, "claim_id": claim_id, "position": i}
                for i, claim_id in enumerate(claim_ids)
            ],
        )


def run_row(conn: Connection, run_id: int) -> dict[str, Any]:
    """Return one run's settings and status, or raise a 404."""
    row = conn.execute(select(runs).where(runs.c.run_id == run_id)).first()
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return dict(row._mapping)


def claim_rows(conn: Connection, run_id: int) -> list[dict[str, Any]]:
    """Each of a run's claims in order: where it stands, its decision, and the
    first start, time and model cost of the agent's work on it in this run."""
    cost = (
        select(model_calls.c.claim_id, func.sum(model_calls.c.cost).label("cost"))
        .where(model_calls.c.run_id == run_id)
        .group_by(model_calls.c.claim_id)
        .subquery()
    )
    time = (
        select(
            work_periods.c.claim_id,
            func.min(work_periods.c.started_at).label("started_at"),
            func.max(work_periods.c.finished_at).label("finished_at"),
            func.sum(work_periods.c.seconds).label("seconds"),
        )
        .where(work_periods.c.run_id == run_id)
        .group_by(work_periods.c.claim_id)
        .subquery()
    )
    rows = conn.execute(
        select(
            run_claims.c.claim_id,
            claims.c.status,
            decisions.c.decision,
            decisions.c.payout,
            decisions.c.section,
            decisions.c.reason,
            time.c.started_at,
            time.c.finished_at,
            time.c.seconds,
            cost.c.cost,
        )
        .join(claims, claims.c.claim_id == run_claims.c.claim_id)
        .outerjoin(decisions, decisions.c.claim_id == run_claims.c.claim_id)
        .outerjoin(time, time.c.claim_id == run_claims.c.claim_id)
        .outerjoin(cost, cost.c.claim_id == run_claims.c.claim_id)
        .where(run_claims.c.run_id == run_id)
        .order_by(run_claims.c.position)
    )
    return [
        {
            "claim_id": row.claim_id,
            "status": row.status,
            "decision": (
                {
                    "decision": row.decision,
                    "payout": row.payout,
                    "section": row.section,
                    "reason": row.reason,
                }
                if row.decision
                else None
            ),
            "started_at": row.started_at,
            "finished_at": row.finished_at,
            "seconds": row.seconds or 0.0,
            "cost": row.cost or 0.0,
        }
        for row in rows
    ]


def in_status(rows: list[dict[str, Any]], *statuses: str) -> list[str]:
    """A run's claims in any of the statuses, in order."""
    return [r["claim_id"] for r in rows if r["status"] in statuses]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What a run came to, from the records: decisions by kind, payouts waiting
    for a sign-off, and claims sent back since, left for a handler or still in
    progress."""
    made = [r["decision"]["decision"] for r in rows if r["decision"]]
    return {
        "approved": made.count("approve"),
        "declined": made.count("decline"),
        "referred": made.count("refer"),
        "awaiting_signoff": [
            {"claim_id": r["claim_id"], "payout": r["decision"]["payout"]}
            for r in rows
            if r["status"] == "awaiting_signoff"
        ],
        "sent_back": in_status(rows, "sent_back"),
        "needs_handler": in_status(rows, "needs_handler"),
        "in_progress": in_status(rows, "in_progress", "waiting"),
    }


def run_seconds(rows: list[dict[str, Any]]) -> float:
    """The time of the whole run, from its first claim's start to its last finish."""
    started = [r["started_at"] for r in rows if r["started_at"]]
    finished = [r["finished_at"] for r in rows if r["finished_at"]]
    if not started:
        return 0.0
    return (
        datetime.fromisoformat(max(finished)) - datetime.fromisoformat(min(started))
    ).total_seconds()


def run_record(conn: Connection, run_id: int) -> dict[str, Any]:
    """One run with its claims, its model cost and time, and its summary."""
    rows = claim_rows(conn, run_id)
    return {
        **run_row(conn, run_id),
        "claims": rows,
        "cost": sum(r["cost"] for r in rows),
        "seconds": run_seconds(rows),
        "summary": summary(rows),
    }
