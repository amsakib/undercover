import pytest
from sqlalchemy import func, select

from backend import agent_service
from backend.db import engine
from backend.tables import payments
from backend.tests.records import at_once, decide, record


def test_start_claim(client):
    response = client.post("/api/claims/CLM-1001/start", json={"thread_id": "thread-1"})
    assert response.json()["status"] == "in_progress"
    assert (
        client.post(
            "/api/claims/CLM-1001/start", json={"thread_id": "thread-1"}
        ).status_code
        == 409
    )


def test_start_unknown_claim(client):
    assert (
        client.post(
            "/api/claims/CLM-0000/start", json={"thread_id": "thread-1"}
        ).status_code
        == 404
    )


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_and_refer_are_decided(client, decision):
    claim = decide(client, "CLM-1001", decision, 0).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == decision
    assert claim["decision"]["section"] == "Section 3. Trip Delay"
    paid = client.post("/api/claims/CLM-1001/payments", json={"amount": 1})
    assert paid.status_code == 409


def test_decision_needs_claim_in_progress(client):
    response = client.post("/api/claims/CLM-1001/decision", json=record("decline", 0))
    assert response.status_code == 409


def test_approve_at_limit_stays_in_progress_until_paid(client):
    claim = decide(client, "CLM-1001", payout=1000.0).json()
    assert claim["status"] == "in_progress"
    assert claim["payment"] is None
    paid = client.post("/api/claims/CLM-1001/payments", json={"amount": 1000.0})
    assert paid.json()["status"] == "decided"
    assert paid.json()["payment"]["amount"] == 1000.0
    assert paid.json()["payment"]["paid_by"] == "UnderCover Agent"
    assert paid.json()["payment"]["signed_off_by"] is None
    assert paid.json()["payment"]["signed_off_at"] is None


def test_payment_must_match_payout(client):
    decide(client, "CLM-1001", payout=200.0)
    paid = client.post("/api/claims/CLM-1001/payments", json={"amount": 250.0})
    assert paid.status_code == 409


def test_a_repeated_payment_is_done(client):
    decide(client, "CLM-1001", payout=200.0)
    first = client.post("/api/claims/CLM-1001/payments", json={"amount": 200.0})
    again = client.post("/api/claims/CLM-1001/payments", json={"amount": 200.0})
    assert again.status_code == 200
    assert again.json()["payment"] == first.json()["payment"]
    other = client.post("/api/claims/CLM-1001/payments", json={"amount": 150.0})
    assert other.status_code == 409


def test_a_payment_over_the_limit_is_refused_before_the_claim_is_read(client):
    claim = decide(client, "CLM-1001", payout=1250.0).json()
    assert claim["status"] == "awaiting_signoff"
    for claim_id in ("CLM-1001", "CLM-1002", "CLM-9999"):
        paid = client.post(f"/api/claims/{claim_id}/payments", json={"amount": 1250})
        assert paid.status_code == 403
        assert paid.json()["detail"] == (
            "A payment over 1,000.00 is paid by a handler's sign-off"
        )
    assert client.get("/api/claims/CLM-1001").json()["payment"] is None


def test_the_limit_is_the_setting(client):
    body = {**client.get("/api/settings").json()["settings"], "approval_limit": 2000}
    client.post("/api/settings", json=body)
    decide(client, "CLM-1001", payout=1250.0)
    paid = client.post("/api/claims/CLM-1001/payments", json={"amount": 1250.0})
    assert paid.json()["payment"]["paid_by"] == "UnderCover Agent"


def test_the_sign_off_pays_and_tells_the_agent(client, resumed):
    decide(client, "CLM-1001", payout=1250.0)
    claim = client.post(
        "/api/claims/CLM-1001/sign-off",
    ).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["signed_off_by"] == "HND-01"
    assert claim["decision"]["signed_off_at"]
    assert claim["payment"]["amount"] == 1250
    assert claim["payment"]["paid_by"] == "Dana Whitfield"
    assert claim["payment"]["signed_off_by"] == "HND-01"
    assert claim["payment"]["signed_off_at"] == claim["decision"]["signed_off_at"]
    assert resumed == ["CLM-1001"]


def test_the_agent_is_told_after_the_sign_off_is_saved(client, monkeypatch):
    seen = []
    monkeypatch.setattr(
        agent_service,
        "resume",
        lambda claim_id: seen.append(
            client.get(f"/api/claims/{claim_id}").json()["status"]
        ),
    )
    decide(client, "CLM-1001", payout=1250.0)
    client.post(
        "/api/claims/CLM-1001/sign-off",
    )
    assert seen == ["decided"]


def test_a_signed_off_claim_is_paid_once(client):
    decide(client, "CLM-1001", payout=1250.0)
    client.post("/api/claims/CLM-1001/sign-off")
    again = client.post("/api/claims/CLM-1001/sign-off")
    assert again.status_code == 409
    paid = client.post("/api/claims/CLM-1001/payments", json={"amount": 1250.0})
    assert paid.status_code == 403
    with engine().connect() as conn:
        rows = conn.scalar(
            select(func.count())
            .select_from(payments)
            .where(payments.c.claim_id == "CLM-1001")
        )
    assert rows == 1


def test_two_sign_offs_at_once_pay_once(client, monkeypatch, resumed):
    """Both requests read the claim waiting for sign-off before either changes it."""
    decide(client, "CLM-1001", payout=1250.0)
    codes = at_once(
        monkeypatch,
        [lambda: client.post("/api/claims/CLM-1001/sign-off").status_code] * 2,
    )
    assert sorted(codes) == [200, 409]
    assert resumed == ["CLM-1001"]
    with engine().connect() as conn:
        assert conn.scalar(select(func.count()).select_from(payments)) == 1


def test_a_signed_off_claim_cannot_be_released(client):
    decide(client, "CLM-1001", payout=1250.0)
    client.post(
        "/api/claims/CLM-1001/sign-off",
    )
    released = client.post(
        "/api/claims/CLM-1001/release",
        json={"reason": "x"},
    )
    assert released.status_code == 409
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["attempts"] == 0


def test_start_stores_the_thread(client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "CLM-1001-abc"})
    assert client.get("/api/claims/CLM-1001").json()["thread_id"] == "CLM-1001-abc"
    assert client.get("/api/claims").json()[0]["thread_id"] == "CLM-1001-abc"
    assert client.post("/api/claims/CLM-1002/start").status_code == 422


def test_sign_off_needs_awaiting_signoff(client):
    decide(client, "CLM-1001", payout=200.0)
    response = client.post(
        "/api/claims/CLM-1001/sign-off",
    )
    assert response.status_code == 409


def test_steps_in_order(client):
    for i in range(3):
        client.post(
            "/api/claims/CLM-1001/steps",
            json={"kind": "message", "text": str(i), "detail": None},
        )
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [s["text"] for s in steps] == ["0", "1", "2"]
    assert [s["detail"] for s in steps] == [None, None, None]
    assert client.get("/api/claims/CLM-0000/steps").status_code == 404


LOOKUP = {
    "lookup": "term",
    "subject": 'The term "unattended"',
    "files": [
        {
            "file": "glossary.yaml",
            "source": {"system": "Wording", "owner": "Legal", "reviewed": "2026-09-01"},
        }
    ],
}


@pytest.mark.parametrize(
    ("kind", "detail"),
    [
        ("lookup", LOOKUP),
        ("memory_search", {"memory": "search", "query": "delays", "memories": []}),
        ("memory_save", None),
        ("refusal", {"by": "the Gateway"}),
    ],
)
def test_a_step_keeps_its_kind_and_detail(client, kind, detail):
    step = {"kind": kind, "text": "What happened.", "detail": detail}
    client.post("/api/claims/CLM-1001/steps", json=step)
    found = client.get("/api/claims/CLM-1001/steps").json()[0]
    assert {k: found[k] for k in step} == step


def test_a_read_step_is_now_a_lookup(client):
    step = {"kind": "read", "text": "Claims manual 9.", "detail": None}
    assert client.post("/api/claims/CLM-1001/steps", json=step).status_code == 422


def test_every_operation_is_named_documented_and_has_no_optional_inputs(client):
    spec = client.get("/openapi.json").json()
    operations = [op for path in spec["paths"].values() for op in path.values()]
    assert len(operations) == 57
    for op in operations:
        assert op["operationId"]
        assert op["summary"] or op["description"]
        assert all(p["required"] for p in op.get("parameters", [])), op["operationId"]
    for name, schema in spec["components"]["schemas"].items():
        if "properties" in schema and not name.endswith("Error"):
            assert set(schema["properties"]) == set(schema.get("required", [])), name


def test_queue_shows_the_decision(client):
    decide(client, "CLM-1001", "decline", 0)
    first = client.get("/api/claims").json()[0]
    assert first["decision"] == {"decision": "decline", "payout": 0}


def test_an_approval_at_0_is_refused(client):
    refused = decide(client, "CLM-1024", "approve", 0)
    assert refused.status_code == 422
    assert "decline or refer" in refused.json()["detail"]
    claim = client.get("/api/claims/CLM-1024").json()
    assert claim["decision"] is None
    assert claim["status"] == "in_progress"
