"""Sending a decision back with a note: who may, when, what is kept, and who
takes the claim for work afterwards."""

import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from backend import agent_service
from backend.agent_service import resume
from backend.db import engine
from backend.main import app
from backend.tables import claims, payments
from backend.tests.records import at_once, decide, record
from backend.tests.tokens import MARCUS, agent_headers, headers

NOTE = "The hotel receipt covers two nights, but the delay was one."


def send_back(client, claim_id="CLM-1001", note=NOTE):
    return client.post(f"/api/claims/{claim_id}/send-back", json={"note": note})


def take(client, taken_by, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/take", json={"taken_by": taken_by})


def payments_made():
    with engine().connect() as conn:
        return conn.scalar(select(func.count()).select_from(payments))


def heard(claim_id, minutes_ago):
    at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    with engine().begin() as conn:
        conn.execute(
            update(claims)
            .where(claims.c.claim_id == claim_id)
            .values(resume_heard_at=at.isoformat(timespec="seconds"))
        )


def dispatched(client):
    body = {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    run = client.post("/api/dispatches", json=body).json()
    return [c["claim_id"] for c in run["claims"]]


def test_a_decision_is_sent_back_whole_with_its_note(client, resumed):
    held = decide(client, "CLM-1001", payout=1250.0).json()
    claim = send_back(client, note=f"  {NOTE}  ").json()
    assert claim["status"] == "sent_back"
    assert claim["decision"] is None
    assert claim["payment"] is None
    [kept] = claim["sent_back"]
    assert kept["decision"] == held["decision"]
    assert kept["note"] == NOTE
    assert kept["sent_back_by"] == "HND-01"
    assert kept["sent_back_by_name"] == "Dana Whitfield"
    assert kept["sent_back_at"]
    step = client.get("/api/claims/CLM-1001/steps").json()[-1]
    assert (step["kind"], step["text"]) == ("sent_back", NOTE)
    assert step["detail"] == {"sent_back_by": "Dana Whitfield"}
    assert resumed == ["CLM-1001"]


def test_a_new_approval_needs_a_new_calculation(client):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    take(client, "resume")
    again = client.post("/api/claims/CLM-1001/decision", json=record(payout=1250.0))
    assert again.status_code == 422


def test_a_second_send_back_keeps_both_in_order(client):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client, note="First.")
    take(client, "dispatch")
    decide(client, "CLM-1001", payout=1100.0)
    claim = send_back(client, note="Second.").json()
    assert [s["note"] for s in claim["sent_back"]] == ["First.", "Second."]
    assert [s["decision"]["payout"] for s in claim["sent_back"]] == [1250, 1100]


@pytest.mark.parametrize(
    "body", [{}, *({"note": note} for note in ("", "  ", "x" * 1001))]
)
def test_the_note_is_required_and_at_most_1000_characters(client, body):
    decide(client, "CLM-1001", payout=1250.0)
    sent = client.post("/api/claims/CLM-1001/send-back", json=body)
    assert sent.status_code == 422
    assert client.get("/api/claims/CLM-1001").json()["status"] == "awaiting_signoff"


def test_only_a_handler_who_can_sign_off_sends_back(client):
    decide(client, "CLM-1001", payout=1250.0)
    marcus = TestClient(app, headers=headers(MARCUS))
    assert send_back(marcus).status_code == 403
    assert send_back(TestClient(app, headers=agent_headers())).status_code == 401
    assert client.get("/api/claims/CLM-1001").json()["status"] == "awaiting_signoff"


def test_only_a_claim_waiting_for_sign_off_is_sent_back(client):
    assert send_back(client).status_code == 409
    decide(client, "CLM-1001", payout=200.0)
    assert send_back(client).status_code == 409
    assert send_back(client, "CLM-9999").status_code == 404


def test_an_evaluations_copy_is_not_sent_back(client):
    body = {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    run = client.post(
        "/api/evaluations", json={**body, "eval_set": "evaluation", "tiny": True}
    ).json()
    copy = run["claims"][0]["claim_id"]
    decide(client, copy, payout=1250.0)
    refused = send_back(client, copy)
    assert refused.status_code == 409
    assert "evaluation's copy" in refused.json()["detail"]


def test_a_sign_off_and_a_send_back_at_once_give_one(client, monkeypatch):
    decide(client, "CLM-1001", payout=1250.0)
    codes = at_once(
        monkeypatch,
        [
            lambda: client.post("/api/claims/CLM-1001/sign-off").status_code,
            lambda: send_back(client).status_code,
        ],
    )
    assert sorted(codes) == [200, 409]
    claim = client.get("/api/claims/CLM-1001").json()
    signed = codes[0] == 200
    assert claim["status"] == ("decided" if signed else "sent_back")
    assert len(claim["sent_back"]) == (0 if signed else 1)
    assert payments_made() == (1 if signed else 0)


def test_a_sent_back_claim_is_taken_once(client, monkeypatch):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    codes = at_once(
        monkeypatch,
        [
            lambda: take(client, "resume").status_code,
            lambda: take(client, "dispatch").status_code,
        ],
    )
    assert sorted(codes) == [200, 409]
    assert client.get("/api/claims/CLM-1001").json()["status"] == "in_progress"


def test_only_the_agents_key_takes_a_claim_or_says_it_is_going():
    handler = TestClient(app, headers=headers())
    assert take(handler, "resume").status_code == 401
    assert handler.post("/api/claims/CLM-1001/heartbeat").status_code == 401


def test_a_dispatch_takes_claims_sent_back(client):
    decide(client, "CLM-1001", payout=1250.0)
    assert "CLM-1001" not in dispatched(client)
    send_back(client)
    assert "CLM-1001" in dispatched(client)


def test_a_dispatch_leaves_a_claim_being_resumed_until_it_goes_quiet(client):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    assert take(client, "resume").json()["being_resumed"] is True
    assert "CLM-1001" not in dispatched(client)
    heard("CLM-1001", minutes_ago=6)
    assert client.get("/api/claims/CLM-1001").json()["being_resumed"] is False
    assert "CLM-1001" in dispatched(client)
    client.post("/api/claims/CLM-1001/heartbeat")
    assert "CLM-1001" not in dispatched(client)


def test_a_claim_taken_by_a_dispatch_is_not_being_resumed(client):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    assert take(client, "dispatch").json()["being_resumed"] is False


def test_a_claim_started_again_after_a_resume_failed_is_not_being_resumed(client):
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    take(client, "resume")
    client.post("/api/claims/CLM-1001/release", json={"reason": "It failed."})
    again = client.post("/api/claims/CLM-1001/start", json={"thread_id": "thread-2"})
    assert again.json()["being_resumed"] is False


def test_a_runs_summary_shows_its_claims_sent_back(client):
    body = {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    run = client.post("/api/dispatches", json=body).json()
    decide(client, "CLM-1001", payout=1250.0)
    send_back(client)
    finished = client.post(f"/api/runs/{run['run_id']}/finish").json()
    assert finished["summary"]["sent_back"] == ["CLM-1001"]
    assert "CLM-1001" not in finished["summary"]["in_progress"]


def test_a_send_back_stands_when_the_agent_is_unreachable(client, monkeypatch, caplog):
    monkeypatch.setattr(agent_service, "resume", resume)

    def refuses(url, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", refuses)
    decide(client, "CLM-1001", payout=1250.0)
    with caplog.at_level(logging.WARNING):
        sent = send_back(client)
    assert sent.json()["status"] == "sent_back"
    assert "The agent was not told about CLM-1001" in caplog.text


def test_sending_back_isnt_in_the_agents_api(client):
    spec = client.get("/api/agent/openapi.json").json()
    operations = [
        op["operationId"] for p in spec["paths"].values() for op in p.values()
    ]
    assert len(operations) == 6
    assert not {"send_back_claim", "take_sent_back_claim"} & set(operations)
