"""The records of the rounds of improvement: changing, ending and stopping a round,
and what the rounds have found, built from the records: a version's scores on each
labelled set, what a round has spent, what it still needs, and what the improver
sees."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, func, select, update

from backend.business_settings import models_allowed
from backend.clock import now
from backend.diffs import diff
from backend.evaluation_records import scored
from backend.run_records import stop_run
from backend.schemas import EvalSet
from backend.tables import (
    answer_key,
    claims,
    grades,
    model_calls,
    recipes,
    round_decisions,
    rounds,
    run_claims,
    runs,
    versions,
)
from backend.verdict import RULE
from backend.version_records import (
    as_written,
    current_version,
    handler_names,
    latest,
    row_of,
    version_row,
)

EVAL_SETS: tuple[EvalSet, ...] = ("evaluation", "held_out")
RUNS_NEEDED: dict[EvalSet, int] = {"evaluation": 1, "held_out": 2}
WORKING = ("first_evaluations", "improver_working", "evaluating", "verdict")
AWAITING = ("awaiting_change", "awaiting_recipe")
OPEN = (*WORKING, *AWAITING)
WEAKEST = 5
YES = 0.5


def average(measured: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The average of each measure over some runs, over only the runs that have
    it; a measure no run has is None."""
    if not measured:
        return None
    averaged: dict[str, Any] = {}
    for name in measured[0]:
        values = [m[name] for m in measured if m[name] is not None]
        averaged[name] = sum(values) / len(values) if values else None
    return averaged


def round_runs(conn: Connection, version: int, eval_set: EvalSet) -> list[int]:
    """The finished whole-set evaluations that rounds ran on a version, oldest
    first."""
    return list(
        conn.scalars(
            select(runs.c.run_id)
            .where(
                runs.c.version == version,
                runs.c.eval_set == eval_set,
                runs.c.round_id.is_not(None),
                runs.c.tiny.is_(False),
                runs.c.status == "finished",
            )
            .order_by(runs.c.run_id)
        )
    )


def set_scores(conn: Connection, version: int, eval_set: EvalSet) -> dict[str, Any]:
    """A version's average on one set, with how many runs it is over."""
    run_ids = round_runs(conn, version, eval_set)
    measured = [scored(conn, run_id)["measures"] for run_id in run_ids]
    return {"runs": len(run_ids), "measures": average(measured)}


def version_scores(conn: Connection, version: int) -> dict[str, Any]:
    """A version's scores on each set: the average of the finished whole-set
    evaluations rounds ran on it."""
    return {eval_set: set_scores(conn, version, eval_set) for eval_set in EVAL_SETS}


def evaluations_needed(conn: Connection, version: int) -> list[EvalSet]:
    """The evaluations a version still needs for its scores: one on the
    evaluation set and two on the held-out set."""
    return [
        eval_set
        for eval_set, needed in RUNS_NEEDED.items()
        for _ in range(needed - len(round_runs(conn, version, eval_set)))
    ]


def round_row(conn: Connection, round_id: int) -> dict[str, Any]:
    """One round's record, or a 404."""
    row = conn.execute(select(rounds).where(rounds.c.round_id == round_id)).first()
    if row is None:
        raise HTTPException(404, f"No round {round_id}")
    return dict(row._mapping)


def open_round(conn: Connection) -> int | None:
    """The round that is open, if any."""
    return conn.scalar(select(rounds.c.round_id).where(rounds.c.stage.in_(OPEN)))


def set_round(
    conn: Connection, round_id: int, while_in: tuple[str, ...] = OPEN, **values: Any
) -> bool:
    """Change a round's record, if it is still in one of these stages, and say whether
    it was."""
    changed = conn.execute(
        update(rounds)
        .where(rounds.c.round_id == round_id, rounds.c.stage.in_(while_in))
        .values(**values)
    )
    return changed.rowcount > 0


def finish_round(conn: Connection, round_id: int) -> None:
    """Finish a round that is open, rolling back a version it never decided on."""
    if set_round(conn, round_id, stage="finished", proposal=None, finished_at=now()):
        roll_back_tried(conn, round_id)


def stop_round(
    conn: Connection, round_id: int, reason: str, while_in: tuple[str, ...] = WORKING
) -> None:
    """Stop a round that is still in one of these stages, with the reason, and its
    evaluation with it, rolling back a version it never decided on."""
    if set_round(
        conn,
        round_id,
        while_in,
        stage="stopped",
        proposal=None,
        finished_at=now(),
        stop_reason=reason,
    ):
        roll_back_tried(conn, round_id)
        for run_id in round_run_ids(conn, round_id):
            stop_run(conn, run_id, reason)


def roll_back_tried(conn: Connection, round_id: int) -> None:
    """Roll back a version the round saved but never decided on."""
    conn.execute(
        update(versions)
        .where(versions.c.round_id == round_id, versions.c.status == "tried")
        .values(status="rolled_back")
    )


def round_run_ids(conn: Connection, round_id: int) -> list[int]:
    """Every run a round started."""
    return list(conn.scalars(select(runs.c.run_id).where(runs.c.round_id == round_id)))


def spent(conn: Connection, round_id: int) -> float:
    """What a round has spent: the improver's model calls, its evaluations'
    claims and the judge's calls on them."""
    run_ids = round_run_ids(conn, round_id)
    improver = conn.scalar(
        select(func.sum(model_calls.c.cost)).where(model_calls.c.round_id == round_id)
    )
    claims_cost = conn.scalar(
        select(func.sum(model_calls.c.cost)).where(model_calls.c.run_id.in_(run_ids))
    )
    judge = conn.scalar(
        select(func.sum(grades.c.cost)).where(grades.c.run_id.in_(run_ids))
    )
    return (improver or 0.0) + (claims_cost or 0.0) + (judge or 0.0)


def spending(conn: Connection, round_id: int) -> dict[str, Any]:
    """A round's spending limit, what it has spent and what's left, and whether
    it was stopped."""
    row = round_row(conn, round_id)
    limit = row["settings"]["spending_limit"]
    used = spent(conn, round_id)
    return {
        "spent": used,
        "limit": limit,
        "left": max(limit - used, 0.0),
        "stopped": row["stage"] == "stopped",
    }


def highest_cost_per_claim(conn: Connection) -> dict[str, float]:
    """The highest cost per claim any run has had, for each model."""
    per_run = (
        select(
            runs.c.model,
            (
                func.coalesce(
                    select(func.sum(model_calls.c.cost))
                    .where(model_calls.c.run_id == runs.c.run_id)
                    .scalar_subquery(),
                    0.0,
                )
                / select(func.count())
                .where(run_claims.c.run_id == runs.c.run_id)
                .scalar_subquery()
            ).label("per_claim"),
        )
        .where(
            select(func.count())
            .where(model_calls.c.run_id == runs.c.run_id)
            .scalar_subquery()
            > 0
        )
        .subquery()
    )
    rows = conn.execute(
        select(per_run.c.model, func.max(per_run.c.per_claim)).group_by(per_run.c.model)
    )
    return {model: highest for model, highest in rows}


def set_size(conn: Connection, eval_set: EvalSet) -> int:
    """How many claims a whole labelled set holds."""
    return conn.execute(
        select(func.count()).where(answer_key.c.eval_set == eval_set)
    ).scalar_one()


def prices() -> dict[str, tuple[float, float]]:
    """Each model allowed's input and output price."""
    return {m["model"]: (m["input_price"], m["output_price"]) for m in models_allowed()}


def decisions_of(conn: Connection, round_id: int) -> list[dict[str, Any]]:
    """A round's approvals and rejections, in order, with who made them."""
    names = handler_names(conn)
    rows = conn.execute(
        select(round_decisions)
        .where(round_decisions.c.round_id == round_id)
        .order_by(round_decisions.c.decision_id)
    )
    return [
        {**dict(row._mapping), "decided_by_name": names.get(row.decided_by)}
        for row in rows
    ]


def proposal_view(conn: Connection, proposal: dict[str, Any]) -> dict[str, Any]:
    """A proposal with what it would change, as a diff."""
    if proposal["kind"] == "change":
        current = version_row(conn, current_version(conn))
        return {
            **proposal,
            "before": {k: current[k] for k in ("model", "reasoning_effort")},
            "diff": diff(current["instructions"], proposal["instructions"]),
        }
    recipe = row_of(conn, recipes, latest(conn, recipes))
    return {**proposal, "diff": diff(recipe["text"], proposal["recipe"])}


def round_record(conn: Connection, round_id: int) -> dict[str, Any]:
    """One round with its decisions, its cost and its pending proposal as a
    diff."""
    row = round_row(conn, round_id)
    proposal = row["proposal"] and proposal_view(conn, row["proposal"])
    names = handler_names(conn)
    return {
        **row,
        "proposal": proposal,
        "started_by_name": names.get(row["started_by"]),
        "decisions": decisions_of(conn, round_id),
        "cost": spent(conn, round_id),
        "evaluation_sets": [s for s, n in RUNS_NEEDED.items() for _ in range(n)],
    }


def yes(probability: float) -> str:
    """A check's probability as yes or no."""
    return "yes" if probability >= YES else "no"


def beside_handler(conn: Connection, claim: dict[str, Any]) -> dict[str, Any]:
    """One evaluation claim with the agent's answer beside the handler's, and the
    judge's grade."""
    summary = conn.scalar(
        select(claims.c.data["summary"].as_string()).where(
            claims.c.claim_id == claim["claim_id"]
        )
    )
    decision = claim["decision"] or {}
    grade = claim["grade"]
    return {
        "claim_id": claim["copy_of"],
        "summary": summary,
        "handler": claim["handler"],
        "agent": {
            "decision": claim["agent"]["decision"],
            "payout": claim["agent"]["payout"],
            "reasons": decision.get("reason", "Nothing recorded"),
            "section": decision.get("section"),
        },
        "judge": grade
        and {
            "grade": round(grade["score"], 2),
            "letter": grade["letter"],
            "same_grounds": yes(grade["same_grounds"]),
            "same_section": yes(grade["same_section"]),
        },
    }


def mistakes(conn: Connection, version: int) -> dict[str, Any]:
    """From a version's latest evaluation on the evaluation set: the claims it
    got wrong, and the right ones it explained least well."""
    run_ids = round_runs(conn, version, "evaluation")
    if not run_ids:
        return {"wrong": [], "explained_least_well": []}
    found = scored(conn, run_ids[-1])["claims"]
    right = [c for c in found if c["right"] and c["grade"]]
    weakest = sorted(right, key=lambda c: c["grade"]["score"])[:WEAKEST]
    return {
        "wrong": [beside_handler(conn, c) for c in found if not c["right"]],
        "explained_least_well": [beside_handler(conn, c) for c in weakest],
    }


def earlier_rounds(conn: Connection, round_id: int) -> list[dict[str, Any]]:
    """What the rounds before this one tried and found."""
    rows = conn.execute(
        select(rounds).where(rounds.c.round_id < round_id).order_by(rounds.c.round_id)
    )
    return [
        {
            "round": row.round_id,
            "recipe_version": row.recipe_version,
            "version_tried": row.version_tried,
            "reason": row.reason,
            "held_out_before": row.before,
            "held_out_after": row.after,
            "verdict": row.verdict,
            "why": row.why,
            "rejected": [
                {"kind": d["kind"], "reason": d["reason"]}
                for d in decisions_of(conn, row.round_id)
                if d["decision"] == "rejected"
            ],
        }
        for row in rows
    ]


def results(conn: Connection, round_id: int) -> dict[str, Any]:
    """What the improver sees in a round: from the held-out set, the scores only."""
    row = round_row(conn, round_id)
    settings = row["settings"]
    current = current_version(conn)
    scores = version_scores(conn, current)
    return {
        "current_version": as_written(conn, current),
        "scores": {name: s["measures"] for name, s in scores.items()},
        "evaluation_set": mistakes(conn, current),
        "earlier_rounds": earlier_rounds(conn, round_id),
        "objectives_on_the_held_out_set": settings["objectives"],
        "noise": settings["noise"],
        "tolerance": settings["tolerance"],
        "rule": RULE,
        "spending_left": round(spending(conn, round_id)["left"], 4),
        "models_allowed": models_allowed(),
    }


def tried_version(conn: Connection, round_id: int) -> int | None:
    """The version a round saved and is trying, if it hasn't been decided."""
    return conn.scalar(
        select(versions.c.version).where(
            versions.c.round_id == round_id, versions.c.status == "tried"
        )
    )
