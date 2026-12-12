"""The records of evaluations: copies of a labelled set's claims, worked by the
dispatcher and scored against the handlers' decisions from the backend's own
records."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, insert, select

from backend.judge import UNDECIDED, grade_all
from backend.run_records import add_claims, create_run, run_record
from backend.schemas import EvalSet, EvaluationStart
from backend.scoring import agent_answer, is_right, measures, mistake_cost
from backend.tables import answer_key, claims, grades, held_out_claims


def create_evaluation(
    conn: Connection, version: int, start: EvaluationStart, round_id: int | None
) -> int:
    """Create an evaluation of a version, in a round or on its own, with copies of the
    set's claims, which never show in the queue."""
    run_id = create_run(
        conn, version, kind="evaluation", round_id=round_id, **start.model_dump()
    )
    add_claims(conn, run_id, copy_claims(conn, run_id, start.eval_set, start.tiny))
    return run_id


def originals(conn: Connection, eval_set: EvalSet) -> dict[str, Any]:
    """The records of a labelled set's claims: the queue's, or the held-out ones."""
    if eval_set == "evaluation":
        query = select(claims.c.claim_id, claims.c.data).where(
            claims.c.evaluation_id.is_(None)
        )
    else:
        query = select(held_out_claims.c.claim_id, held_out_claims.c.data)
    return {row.claim_id: row.data for row in conn.execute(query)}


def copy_claims(
    conn: Connection, run_id: int, eval_set: EvalSet, tiny: bool
) -> list[str]:
    """Copy the set's claims, whole or only its tiny ones, with new ids, such as
    E7-CLM-1101, written into their records too."""
    query = select(answer_key.c.claim_id).where(answer_key.c.eval_set == eval_set)
    if tiny:
        query = query.where(answer_key.c.tiny)
    labelled = conn.scalars(query.order_by(answer_key.c.position)).all()
    records = originals(conn, eval_set)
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


NOT_GRADED = dict.fromkeys(UNDECIDED)


def grades_of(conn: Connection, run_id: int) -> dict[str, dict[str, Any]]:
    """The judge's grade on each of an evaluation's graded claims."""
    rows = conn.execute(
        select(grades).where(grades.c.run_id == run_id, grades.c.score.is_not(None))
    )
    return {
        row.claim_id: {
            "score": row.score,
            "letter": row.letter,
            "same_grounds": row.same_grounds,
            "same_section": row.same_section,
            "cost": row.cost,
        }
        for row in rows
    }


def grade_evaluation(conn: Connection, run_id: int) -> None:
    """Grade every claim of a finished evaluation against the handler's reason,
    all at once, recording a claim the judge couldn't grade as not graded."""
    claims_scored = scored(conn, run_id)["claims"]
    pairs = [
        (
            {k: c["handler"][k] for k in ("decision", "reason", "reference")},
            c["decision"]
            and {
                "decision": c["decision"]["decision"],
                "reason": c["decision"]["reason"],
                "section": c["decision"]["section"],
            },
        )
        for c in claims_scored
    ]
    graded = grade_all(pairs)
    conn.execute(
        insert(grades),
        [
            {"run_id": run_id, "claim_id": c["claim_id"], **(g or NOT_GRADED)}
            for c, g in zip(claims_scored, graded, strict=True)
        ],
    )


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
    found = grades_of(conn, run_id)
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
                "handler": {
                    **decided,
                    "reason": handler.reason,
                    "reference": handler.reference,
                },
                "right": is_right(answer, decided),
                "mistake_cost": mistake_cost(answer, decided),
                "grade": found.get(claim["claim_id"]),
            }
        )
    return {**record, "claims": rows, "measures": measures(rows, record["seconds"])}
