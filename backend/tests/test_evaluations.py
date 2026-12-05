import pytest
from sqlalchemy import func, select

from backend import agent_service
from backend.db import engine, reseed
from backend.tables import answer_key, held_out_claims, runs
from backend.tests.test_write import decide

TINY = {"concurrency": 5, "model": "stub", "reasoning_effort": "none", "tiny": True}


def evaluation(client, eval_set="held_out", **changes):
    body = {**TINY, "eval_set": eval_set, **changes}
    return client.post("/api/evaluations", json=body).json()


def count(table, *where):
    with engine().connect() as conn:
        return conn.scalar(select(func.count()).select_from(table).where(*where))


def test_seeding_stores_the_held_out_claims_and_the_answer_key(client):
    queue = {c["claim_id"] for c in client.get("/api/claims").json()}
    assert count(held_out_claims) == 25
    with engine().connect() as conn:
        held_out = set(conn.scalars(select(held_out_claims.c.claim_id)))
    assert not held_out & queue
    assert count(answer_key) == 50
    for eval_set in ("evaluation", "held_out"):
        assert count(answer_key, answer_key.c.eval_set == eval_set) == 25
        assert (
            count(answer_key, answer_key.c.eval_set == eval_set, answer_key.c.tiny) == 5
        )


def test_reseeding_empties_the_evaluations_and_runs(client):
    evaluation(client)
    reseed()
    assert count(runs) == 0
    assert client.get("/api/evaluations").json() == []
    assert len(client.get("/api/claims").json()) == 25


def test_an_evaluation_copies_its_claims_out_of_the_queue(client):
    before = client.get("/api/claims").json()
    run = evaluation(client, "evaluation", tiny=False, concurrency=25)
    ids = [c["claim_id"] for c in run["claims"]]
    assert len(ids) == 25
    assert ids[0] == f"E{run['run_id']}-CLM-1001"
    assert client.get("/api/claims").json() == before
    copy = client.get(f"/api/claims/{ids[0]}").json()
    assert copy["claim_id"] == ids[0]
    assert copy["evaluation_id"] == run["run_id"]
    assert copy["status"] == "waiting"
    assert run["kind"] == "evaluation"
    assert run["eval_set"] == "evaluation"
    assert run["tiny"] is False


def test_a_dispatch_never_carries_on_a_copy(client):
    run = evaluation(client)
    copy = run["claims"][0]["claim_id"]
    client.post(f"/api/claims/{copy}/start", json={"thread_id": "t"})
    dispatch = client.post(
        "/api/dispatches",
        json={"concurrency": 3, "model": "stub", "reasoning_effort": "none"},
    ).json()
    assert copy not in [c["claim_id"] for c in dispatch["claims"]]


def test_a_copy_holds_nothing_from_the_answer_key(client):
    run = evaluation(client)
    copy_id = run["claims"][0]["claim_id"]
    copy = client.get(f"/api/claims/{copy_id}").json()
    original = client.get("/api/claims/CLM-1001").json()
    assert set(copy) == set(original)
    assert copy["story"]
    assert copy["decision"] is None
    for field in ("payout", "reason", "tiny", "handler_id", "copy_of"):
        assert field not in copy


def test_a_copy_cannot_be_signed_off(client):
    run = evaluation(client)
    copy_id = run["claims"][0]["claim_id"]
    decide(client, copy_id, "approve", 1250)
    response = client.post(
        f"/api/claims/{copy_id}/sign-off",
    )
    assert response.status_code == 409
    held = client.get(f"/api/claims/{copy_id}").json()
    assert held["status"] == "awaiting_signoff"
    assert held["decision"]["signed_off_by"] is None


def work(client, claim_id, run_id, period, cost):
    start, finish = period
    client.post(
        f"/api/claims/{claim_id}/work-periods",
        json={
            "run_id": run_id,
            "started_at": f"2026-12-01T10:{start}+00:00",
            "finished_at": f"2026-12-01T10:{finish}+00:00",
        },
    )
    client.post(
        f"/api/claims/{claim_id}/model-calls",
        json={"run_id": run_id, "input_tokens": 1, "output_tokens": 1, "cost": cost},
    )


def test_the_measures_match_ones_worked_out_by_hand(client):
    run = evaluation(client)
    run_id = run["run_id"]

    def copy(claim_id):
        return f"E{run_id}-{claim_id}"

    assert [c["claim_id"] for c in run["claims"]] == [
        copy(c) for c in ("CLM-1104", "CLM-1106", "CLM-1110", "CLM-1112", "CLM-1114")
    ]
    decide(client, copy("CLM-1104"), "approve", 250)  # right
    decide(client, copy("CLM-1106"), "approve", 200)  # wrong amount: 50
    decide(client, copy("CLM-1112"), "decline", 0)  # wrongful decline: 1,500
    decide(client, copy("CLM-1114"), "approve", 300)  # wrongful approval: 300
    # CLM-1110 is started and left undecided, a referral, as the handler decided
    client.post(f"/api/claims/{copy('CLM-1110')}/start", json={"thread_id": "t"})
    work(client, copy("CLM-1104"), run_id, ("00:00", "00:10"), 0.01)
    work(client, copy("CLM-1106"), run_id, ("00:05", "00:25"), 0.02)
    work(client, copy("CLM-1112"), run_id, ("00:10", "00:40"), 0.03)
    work(client, copy("CLM-1114"), run_id, ("00:20", "01:00"), 0.0)
    client.post(f"/api/runs/{run_id}/finish")

    scored = client.get(f"/api/evaluations/{run_id}").json()
    assert scored["measures"] == pytest.approx(
        {
            "decision_accuracy": 3 / 5,
            "accuracy": 2 / 5,
            "cost_of_mistakes": 1850,
            "straight_through": 4 / 5,
            "grade": 0.0,
            "judge_cost": 0.0,
            "cost_per_claim": 0.06 / 5,
            "seconds_per_claim": 100 / 5,
            "run_seconds": 60,
        }
    )
    claims = {c["copy_of"]: c for c in scored["claims"]}
    assert claims["CLM-1106"]["handler"]["payout"] == 250
    assert claims["CLM-1106"]["agent"] == {"decision": "approve", "payout": 200}
    assert claims["CLM-1106"]["mistake_cost"] == 50
    assert claims["CLM-1110"]["agent"] == {"decision": "refer", "payout": 0.0}
    assert claims["CLM-1110"]["right"] is True
    assert claims["CLM-1112"]["handler"]["reason"]

    listed = client.get("/api/evaluations").json()
    assert listed[0]["measures"] == scored["measures"]
    assert listed[0]["status"] == "finished"
    assert "claims" not in listed[0]


def test_evaluations_are_listed_newest_first_and_a_stopped_one_shows(client):
    run = evaluation(client)
    first = run["run_id"]
    for c in run["claims"]:
        decide(client, c["claim_id"], "decline", 0)
    client.post(f"/api/runs/{first}/finish")
    second = evaluation(client, "evaluation")["run_id"]
    client.post("/api/runs/stop")
    listed = client.get("/api/evaluations").json()
    assert [(e["run_id"], e["status"]) for e in listed] == [
        (second, "stopped"),
        (first, "finished"),
    ]


def test_a_dispatch_is_not_an_evaluation(client):
    run = client.post(
        "/api/dispatches",
        json={"concurrency": 3, "model": "stub", "reasoning_effort": "none"},
    ).json()
    assert client.get(f"/api/evaluations/{run['run_id']}").status_code == 404


def test_starting_an_evaluation_passes_its_settings_to_the_service(client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        agent_service, "start", lambda path, body: calls.append((path, body))
    )
    body = {"concurrency": 5, "eval_set": "held_out", "tiny": True}
    assert client.post("/api/evaluations/start", json=body).status_code == 202
    assert calls == [("/evaluations", body)]
    bad = {**body, "eval_set": "harder"}
    assert client.post("/api/evaluations/start", json=bad).status_code == 422
