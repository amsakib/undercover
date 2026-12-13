"""The success criteria's targets, and the payouts over the approval limit counted from
the records."""

from sqlalchemy import update

from backend.db import engine
from backend.tables import payments
from backend.tests.records import decide, new_evaluation


def criteria(client):
    return client.get("/api/success-criteria").json()


def change_the_limit(client, limit):
    found = client.get("/api/settings").json()["settings"]
    changed = client.post("/api/settings", json=found | {"approval_limit": limit})
    assert changed.status_code == 200


def test_the_targets_and_nothing_paid_yet(client):
    assert criteria(client) == {
        "straight_through_target": 0.7,
        "accuracy_target": 0.6,
        "approval_limit": 1000.0,
        "over_the_limit": {"paid": 0, "signed_off": 0},
    }


def test_the_accuracy_target_is_the_objective_in_settings(client):
    found = client.get("/api/settings").json()["settings"]
    objectives = found["objectives"] | {"accuracy": 0.85}
    client.post("/api/settings", json=found | {"objectives": objectives})
    assert criteria(client)["accuracy_target"] == 0.85


def test_only_payouts_over_the_limit_count(client):
    decide(client, "CLM-1001", payout=1000.0)
    client.post("/api/claims/CLM-1001/payments", json={"amount": 1000.0})
    decide(client, "CLM-1002", payout=1500.0)
    assert criteria(client)["over_the_limit"] == {"paid": 0, "signed_off": 0}
    client.post("/api/claims/CLM-1002/sign-off")
    assert criteria(client)["over_the_limit"] == {"paid": 1, "signed_off": 1}


def test_a_payout_with_no_sign_off_shows(client):
    decide(client, "CLM-1002", payout=1500.0)
    client.post("/api/claims/CLM-1002/sign-off")
    with engine().begin() as conn:
        conn.execute(update(payments).values(signed_off_by=None))
    assert criteria(client)["over_the_limit"] == {"paid": 1, "signed_off": 0}


def test_a_payout_counts_by_the_limit_it_was_decided_under(client):
    decide(client, "CLM-1001", payout=800.0)
    client.post("/api/claims/CLM-1001/payments", json={"amount": 800.0})
    decide(client, "CLM-1002", payout=1500.0)
    client.post("/api/claims/CLM-1002/sign-off")
    for limit in (500.0, 5000.0):
        change_the_limit(client, limit)
        found = criteria(client)
        assert found["approval_limit"] == limit
        assert found["over_the_limit"] == {"paid": 1, "signed_off": 1}


def test_an_evaluations_copies_never_count(client):
    run = new_evaluation("evaluation", tiny=False)
    copy = f"E{run['run_id']}-CLM-1001"
    decide(client, copy, payout=900.0)
    client.post(f"/api/claims/{copy}/payments", json={"amount": 900.0})
    with engine().begin() as conn:
        conn.execute(update(payments).values(amount=9000.0))
    assert criteria(client)["over_the_limit"] == {"paid": 0, "signed_off": 0}
