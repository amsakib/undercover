"""The records of the dispatcher's runs: creating and stopping a run, what becomes of
its claims when the agent is done with it, each run's claims, with the cost and time of
the agent's work on them in that run, and a summary built from the records."""

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, func, insert, select, update

from backend.claim_records import mark_stopped
from backend.clock import heard_recently, now
from backend.stop_records import being_resumed, clear_stop, stopping, stops_asked
from backend.tables import (
    claims,
    decisions,
    model_calls,
    run_claims,
    runs,
    work_periods,
)
from backend.usage_records import working_since
from backend.version_records import current_version, version_model

WORKED = ("in_progress", "waiting", "sent_back")
UNFINISHED = (*WORKED, "stopped")


def create_run(conn: Connection, version: int, **values: Any) -> int:
    """Create a running run of the given kind and settings, on a version and the
    model its claim agents run with."""
    return conn.execute(
        insert(runs)
        .values(
            status="running",
            version=version,
            **version_model(conn, version),
            started_at=now(),
            heard_at=now(),
            **values,
        )
        .returning(runs.c.run_id)
    ).scalar_one()


def claims_to_work(conn: Connection, max_claims: int | None) -> list[str]:
    """The claims in progress, sent back or waiting, oldest submitted first, leaving
    out those the agent is resuming and those a handler stopped: the first max_claims
    of them, or with None every one."""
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
    found = [
        row.claim_id
        for row in sorted(rows, key=lambda row: row.data["submitted_on"])
        if not being_resumed(row.status, row.resume_heard_at)
    ]
    return found[:max_claims]


def create_dispatch(conn: Connection, concurrency: int, claim_ids: list[str]) -> int:
    """Create a dispatch of these claims, in order."""
    run_id = create_run(
        conn,
        current_version(conn),
        kind="dispatch",
        concurrency=concurrency,
        tiny=False,
    )
    add_claims(conn, run_id, claim_ids)
    return run_id


def stop_run(conn: Connection, run_id: int, reason: str) -> None:
    """Stop a run that is still running, with the reason, or with the one it was
    already being stopped for."""
    conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id, runs.c.status == "running")
        .values(
            status="stopped",
            finished_at=now(),
            stop_reason=func.coalesce(runs.c.stop_reason, reason),
        )
    )


def ask_run_to_stop(conn: Connection, run_id: int, reason: str) -> None:
    """Have a running run stop. It's still running until the agent has let go of its
    claims, so that no other run starts on them."""
    asked = conn.execute(
        update(runs)
        .where(runs.c.run_id == run_id, runs.c.status == "running")
        .values(stop_reason=func.coalesce(runs.c.stop_reason, reason))
    ).rowcount
    if not asked:
        raise HTTPException(409, f"Run {run_id} is {run_row(conn, run_id)['status']}")


def settle_stops(conn: Connection, claim_ids: list[str]) -> None:
    """Have the stops asked of these claims take effect, now that no agent is on them,
    but for one that's being resumed. One that has been decided meanwhile stays so."""
    asked = stops_asked(conn, claim_ids)
    rows = conn.execute(
        select(claims.c.claim_id, claims.c.status, claims.c.resume_heard_at).where(
            claims.c.claim_id.in_(asked.keys())
        )
    ).all()
    for row in rows:
        if being_resumed(row.status, row.resume_heard_at):
            continue
        if row.status == "in_progress":
            mark_stopped(conn, row.claim_id, asked[row.claim_id])
        else:
            clear_stop(conn, row.claim_id)


def let_go(conn: Connection, run_id: int) -> None:
    """Settle the stops asked of the claims of a run that is still running, when the
    agent is done with it."""
    claim_ids = conn.scalars(
        select(run_claims.c.claim_id)
        .join(runs, runs.c.run_id == run_claims.c.run_id)
        .where(runs.c.run_id == run_id, runs.c.status == "running")
    )
    settle_stops(conn, list(claim_ids))


def end_run(conn: Connection, run_id: int, reason: str) -> None:
    """Stop a run that the agent is done with or has gone quiet on."""
    let_go(conn, run_id)
    stop_run(conn, run_id, reason)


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
    first start, time and model cost of the agent's work on it in this run, with when
    it started this time if it's working now."""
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
            claims.c.resume_heard_at,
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
    ).all()
    claim_ids = [row.claim_id for row in rows]
    asked = stopping(conn, claim_ids)
    since = working_since(conn, claim_ids)
    return [
        {
            "claim_id": row.claim_id,
            "status": row.status,
            "stopping": row.claim_id in asked,
            "being_resumed": being_resumed(row.status, row.resume_heard_at),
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
            "working_since": since.get(row.claim_id),
            "seconds": row.seconds or 0.0,
            "cost": row.cost or 0.0,
        }
        for row in rows
    ]


def in_status(rows: list[dict[str, Any]], *statuses: str) -> list[str]:
    """A run's claims in any of the statuses, in order."""
    return [r["claim_id"] for r in rows if r["status"] in statuses]


def approvals(rows: list[dict[str, Any]], status: str) -> list[dict[str, Any]]:
    """A run's approved claims in a status, in order, with their payouts."""
    return [
        {"claim_id": r["claim_id"], "payout": r["decision"]["payout"]}
        for r in rows
        if r["status"] == status and r["decision"]["decision"] == "approve"
    ]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """What a run came to, from the records: decisions by kind, the approvals paid
    and those waiting for a sign-off, and claims sent back since, left for a handler,
    stopped, still in progress or not started. An approved claim is only `decided` once
    it's paid."""
    made = [r["decision"]["decision"] for r in rows if r["decision"]]
    return {
        "approved": made.count("approve"),
        "declined": made.count("decline"),
        "referred": made.count("refer"),
        "paid": approvals(rows, "decided"),
        "awaiting_signoff": approvals(rows, "awaiting_signoff"),
        "sent_back": in_status(rows, "sent_back"),
        "needs_handler": in_status(rows, "needs_handler"),
        "stopped": in_status(rows, "stopped"),
        "in_progress": in_status(rows, "in_progress"),
        "not_started": in_status(rows, "waiting"),
    }


def unfinished(rows: list[dict[str, Any]]) -> list[str]:
    """A run's claims that are left to work, in order, without those the agent is
    resuming."""
    left = [r for r in rows if not r["being_resumed"]]
    return in_status(left, *UNFINISHED)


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
    """One run with its claims, its model cost and time, its summary, whether it's
    being stopped and what's left to work."""
    rows = claim_rows(conn, run_id)
    run = run_row(conn, run_id)
    asked = run["status"] == "running" and run["stop_reason"] is not None
    return {
        **run,
        "stopping": asked and heard_recently(run["heard_at"]),
        "unfinished": unfinished(rows),
        "claims": rows,
        "cost": sum(r["cost"] for r in rows),
        "seconds": run_seconds(rows),
        "summary": summary(rows),
    }
