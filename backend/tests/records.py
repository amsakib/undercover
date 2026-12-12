"""Recording a decision in the backend's tests, with the calculation an approval
needs on file, and sending a claim's changes at the same moment."""

import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import delete, insert, select

from backend.db import engine
from backend.routers import decisions, sent_back
from backend.tables import calculations, claims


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
