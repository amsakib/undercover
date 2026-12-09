import pytest

from backend.tests.records import calculated, decide, record

START = {"thread_id": "thread-1"}


def bill(amount):
    """A payout request for one hospital bill under emergency_medical."""
    line = {
        "description": "Hospital bill",
        "amount": amount,
        "quantity": 1,
        "kind": "expense",
        "nights": 0,
        "hours": 0,
    }
    return {"benefit": "emergency_medical", "lines": [line], "paid_by_others": 0}


def refused(response, missing):
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail.startswith("Claims manual section 14: the decision record needs")
    assert missing in detail


INCOMPLETE = [
    ({**record(), "reason": " "}, "a reason in plain language"),
    ({**record(), "section": ""}, "the section relied on"),
    ({**record(), "decided_by": ""}, "who or what made the decision"),
    (record("approve", 0), "a payout over 0 for an approval"),
    (record("decline", 50), "a payout of 0 for a decline or a referral"),
    (record("refer", 50), "a payout of 0 for a decline or a referral"),
]


@pytest.mark.parametrize("claim_id", ["CLM-1001", "CLM-0000"])
@pytest.mark.parametrize(("body", "missing"), INCOMPLETE)
def test_an_incomplete_record_is_refused_before_the_claim_is_read(
    client, claim_id, body, missing
):
    client.post(f"/api/claims/{claim_id}/start", json=START)
    refused(client.post(f"/api/claims/{claim_id}/decision", json=body), missing)


def test_an_approval_needs_a_calculation_on_file(client):
    client.post("/api/claims/CLM-1001/start", json=START)
    response = client.post("/api/claims/CLM-1001/decision", json=record())
    refused(response, "the calculation for this attempt; work out the payout first")
    assert client.get("/api/claims/CLM-1001").json()["decision"] is None


def test_a_calculation_from_an_earlier_attempt_is_not_on_file(client):
    client.post("/api/claims/CLM-1001/start", json=START)
    calculated("CLM-1001", 200.0)
    client.post("/api/claims/CLM-1001/release", json={"reason": "The model failed."})
    client.post("/api/claims/CLM-1001/start", json=START)
    response = client.post("/api/claims/CLM-1001/decision", json=record())
    refused(response, "the calculation for this attempt")


def test_an_approval_pays_what_the_calculation_gave(client):
    client.post("/api/claims/CLM-1001/start", json=START)
    calculated("CLM-1001", 180.0)
    response = client.post("/api/claims/CLM-1001/decision", json=record())
    refused(response, "the payout the calculation gave, 180.00")


def test_the_latest_calculation_is_the_one_on_file(client):
    client.post("/api/claims/CLM-1001/start", json=START)
    first = client.post("/api/claims/CLM-1001/payout", json=bill(300)).json()
    latest = client.post("/api/claims/CLM-1001/payout", json=bill(250)).json()
    payout = latest["payout"]
    response = client.post("/api/claims/CLM-1001/decision", json=record(payout=payout))
    decision = response.json()["decision"]
    assert first["payout"] != payout
    assert decision["calculation"] == latest["calculation"]
    assert decision["payout"] == payout


def test_a_complete_approval_holds_its_record(client):
    decision = decide(client, "CLM-1001", payout=200.0).json()["decision"]
    assert decision["decision"] == "approve"
    assert decision["payout"] == 200.0
    assert decision["calculation"] == [{"step": "Hospital bill", "amount": 200.0}]
    assert decision["section"] == "Section 3. Trip Delay"
    assert decision["reason"] == "The delay is covered."
    assert decision["decided_by"] == "UnderCover Agent, version 1"
    assert decision["decided_at"]
    assert decision["manual_version"] == "2026.2"


@pytest.mark.parametrize("kind", ["decline", "refer"])
def test_a_decline_or_referral_holds_no_calculation(client, kind):
    client.post("/api/claims/CLM-1001/start", json=START)
    calculated("CLM-1001", 200.0)
    response = client.post("/api/claims/CLM-1001/decision", json=record(kind, 0))
    decision = response.json()["decision"]
    assert decision["calculation"] == []
    assert decision["manual_version"] == "2026.2"
