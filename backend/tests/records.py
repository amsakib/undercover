"""Records for the backend's tests: a decision, with the calculation an approval
needs on file, a claim's changes sent at the same moment, and runs and rounds created
without asking the agent, whatever else is going."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select

from backend.db import engine
from backend.evaluation_records import create_evaluation
from backend.routers import decisions, sent_back
from backend.routers.rounds import create_round
from backend.run_records import claims_to_work, create_dispatch, run_record
from backend.schemas import EvalSet, EvaluationStart
from backend.tables import calculations, claims
from backend.version_records import current_version


def minutes_ago(minutes):
    """A time in the records, some minutes ago."""
    at = datetime.now(UTC) - timedelta(minutes=minutes)
    return at.isoformat(timespec="seconds")


def calculated(claim_id, payout):
    """Put on file, for the claim's current attempt, a calculation that gives the
    payout."""
    with engine().begin() as conn:
        attempt = conn.execute(
            select(claims.c.attempts).where(claims.c.claim_id == claim_id)
        ).scalar_one()
        conn.execute(
            delete(calculations).where(
                calculations.c.claim_id == claim_id,
                calculations.c.attempt == attempt,
            )
        )
        conn.execute(
            insert(calculations).values(
                claim_id=claim_id,
                attempt=attempt,
                calculation=[{"step": "Hospital bill", "amount": payout}],
                payout=payout,
            )
        )


def record(decision="approve", payout=200.0):
    """A complete decision record's request."""
    return {
        "decision": decision,
        "payout": payout,
        "section": "Section 3. Trip Delay",
        "reason": "The delay is covered.",
        "decided_by": "UnderCover Agent, version 1",
    }


def decide(client, claim_id, decision="approve", payout=200.0):
    """Start a claim and record a decision on it, an approval with its
    calculation."""
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "thread-1"})
    if decision == "approve" and payout:
        calculated(claim_id, payout)
    return client.post(
        f"/api/claims/{claim_id}/decision", json=record(decision, payout)
    )


def at_once(monkeypatch, requests):
    """Send requests that each change a claim at the same moment: none changes it
    until every one has read it. Return their results."""
    together = threading.Barrier(len(requests), timeout=10)
    move = decisions.move_claim

    def meeting(*args, **kwargs):
        together.wait()
        return move(*args, **kwargs)

    for router in (decisions, sent_back):
        monkeypatch.setattr(router, "move_claim", meeting)
    with ThreadPoolExecutor(len(requests)) as threads:
        return [f.result() for f in [threads.submit(send) for send in requests]]


def new_dispatch(concurrency=3, max_claims=None):
    """Create a dispatch, and return its run."""
    with engine().begin() as conn:
        claim_ids = claims_to_work(conn, max_claims)
        return run_record(conn, create_dispatch(conn, concurrency, claim_ids))


def new_evaluation(eval_set: EvalSet = "held_out", tiny=True, concurrency=5):
    """Create an evaluation of the current version, and return its run."""
    start = EvaluationStart(concurrency=concurrency, eval_set=eval_set, tiny=tiny)
    with engine().begin() as conn:
        run_id = create_evaluation(conn, current_version(conn), start, None)
        return run_record(conn, run_id)


def new_round(handler_id="HND-01"):
    """Create a round a handler started, and return its id."""
    with engine().begin() as conn:
        return create_round(conn, handler_id)
