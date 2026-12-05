"""The platform's settings: who can change them, the ranges, the record of each
change, and the approval limit applying to decisions recorded after it."""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.test_write import decide
from backend.tests.tokens import MARCUS, headers


def current(client):
    return client.get("/api/settings").json()["settings"]


def test_the_settings_start_with_the_labs_values(client):
    found = client.get("/api/settings").json()
    assert found["settings"] == {
        "approval_limit": 1000.0,
        "objectives": {"accuracy": 0.6, "grade": 1.0},
        "noise": {
            "accuracy": 0.1,
            "grade": 0.15,
            "cost_per_claim": 0.15,
            "seconds_per_claim": 0.15,
        },
        "tolerance": {
            "accuracy": 0.1,
            "grade": 0.15,
            "cost_per_claim": 1.0,
            "seconds_per_claim": 0.25,
        },
        "spending_limit": 0.5,
        "agents_at_once": 25,
    }
    assert found["changes"] == []


def test_dana_changes_the_settings_and_the_change_is_recorded(client):
    before = current(client)
    changed = client.post("/api/settings", json={**before, "spending_limit": 0.75})
    assert changed.status_code == 200
    assert changed.json()["settings"]["spending_limit"] == 0.75
    [change] = changed.json()["changes"]
    assert change["changed_by"] == "HND-01"
    assert change["changed_by_name"] == "Dana Whitfield"
    assert change["changed_at"]
    assert change["before"]["spending_limit"] == 0.5
    assert change["after"]["spending_limit"] == 0.75


def test_marcus_cant_change_the_settings(client):
    before = current(client)
    body = {**before, "spending_limit": 0.75}
    refused = TestClient(app).post("/api/settings", json=body, headers=headers(MARCUS))
    assert refused.status_code == 403
    assert TestClient(app).post("/api/settings", json=body).status_code == 401
    assert current(client) == before
    assert client.get("/api/settings").json()["changes"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"approval_limit": -1},
        {"spending_limit": -0.5},
        {
            "noise": {
                "accuracy": 2,
                "grade": 0.1,
                "cost_per_claim": 0.1,
                "seconds_per_claim": 0.1,
            }
        },
        {"agents_at_once": 26},
        {"objectives": {"accuracy": 0.6}},
    ],
)
def test_settings_out_of_range_are_refused(client, change):
    response = client.post("/api/settings", json={**current(client), **change})
    assert response.status_code == 422


def test_a_new_approval_limit_applies_to_the_decisions_after_it(client):
    held = decide(client, "CLM-1001", payout=1200.0).json()
    assert held["status"] == "awaiting_signoff"
    assert held["decision"]["approval_limit"] == 1000.0
    client.post("/api/settings", json={**current(client), "approval_limit": 1500.0})
    decided = decide(client, "CLM-1002", payout=1200.0).json()
    assert decided["status"] == "in_progress"
    paid = client.post("/api/claims/CLM-1002/payments", json={"amount": 1200.0})
    assert paid.json()["status"] == "decided"
    assert client.get("/api/claims/CLM-1001").json()["status"] == "awaiting_signoff"
    early = client.post("/api/claims/CLM-1001/payments", json={"amount": 1200.0})
    assert early.status_code == 409


def test_the_models_allowed_come_from_data(client, monkeypatch):
    monkeypatch.delenv("MODEL_NAME", raising=False)
    models = client.get("/api/settings").json()["models_allowed"]
    luna = models[0]
    assert luna["model"] == "openai/gpt-6-luna"
    assert luna["reasoning_efforts"] == ["none", "low", "medium"]
    assert (luna["input_price"], luna["output_price"]) == (0.1, 0.5)
    assert len(models) == 3


def test_with_a_free_model_it_is_the_only_one_allowed(client, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert client.get("/api/settings").json()["models_allowed"] == [
        {
            "model": "openrouter/free",
            "reasoning_efforts": ["default"],
            "input_price": 0.0,
            "output_price": 0.0,
        }
    ]
