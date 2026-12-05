"""What the rounds of improvement have found, built from the records: a version's
scores on each labelled set."""

from typing import Any

from sqlalchemy import Connection, select

from backend.evaluation_records import scored
from backend.schemas import EvalSet
from backend.tables import runs

EVAL_SETS: tuple[EvalSet, ...] = ("evaluation", "held_out")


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


def version_scores(conn: Connection, version: int) -> dict[str, Any]:
    """A version's scores on each set: the average of the finished whole-set
    evaluations rounds ran on it, with how many there were."""
    scores: dict[str, Any] = {}
    for eval_set in EVAL_SETS:
        run_ids = round_runs(conn, version, eval_set)
        measured = [scored(conn, run_id)["measures"] for run_id in run_ids]
        scores[eval_set] = {"runs": len(run_ids), "measures": average(measured)}
    return scores
