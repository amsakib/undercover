"""Holding an approval for a sign-off when the Gateway refuses to pay it."""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.test_write import decide
from backend.tests.tokens import headers

REASON = "Refused by the Gateway: Tool Execution Denied"


def hold(client, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/hold", json={"reason": REASON})


def test_an_approval_is_held_for_a_sign_off_that_pays_it(client, resumed):
    decide(client, "CLM-1001", "approve", 200)
    held = hold(client).json()
    assert held["status"] == "awaiting_signoff"
    assert held["decision"]["hold_reason"] == REASON
    assert held["payment"] is None
    signed = client.post("/api/claims/CLM-1001/sign-off").json()
    assert signed["status"] == "decided"
    assert signed["payment"]["amount"] == 200
    assert resumed == ["CLM-1001"]


def test_only_the_agents_key_holds_a_claim():
    handler = TestClient(app, headers=headers())
    assert hold(handler).status_code == 401
    assert hold(TestClient(app)).status_code == 401


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_a_decline_or_referral_is_not_held(client, decision):
    decide(client, "CLM-1001", decision, 0)
    assert hold(client).status_code == 409


def test_a_claim_with_no_decision_is_not_held(client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "thread-1"})
    assert hold(client).status_code == 409


def test_a_paid_or_waiting_claim_is_not_held(client):
    assert hold(client).status_code == 409
    decide(client, "CLM-1001", "approve", 200)
    client.post("/api/claims/CLM-1001/payments", json={"amount": 200})
    assert hold(client).status_code == 409


def test_holding_isnt_in_the_agents_api(client):
    spec = client.get("/api/agent/openapi.json").json()
    operations = [
        op["operationId"] for p in spec["paths"].values() for op in p.values()
    ]
    assert "hold_for_sign_off" not in operations
