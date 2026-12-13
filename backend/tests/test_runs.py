import pytest
from fastapi.testclient import TestClient

from backend import agent_transport
from backend.main import app
from backend.tests.records import decide, new_dispatch, new_round
from backend.tests.tokens import headers


def release(client, claim_id):
    client.post(
        f"/api/claims/{claim_id}/release",
        json={"reason": "The model broke."},
    )


def period(client, claim_id, run_id, start, finish):
    client.post(
        f"/api/claims/{claim_id}/work-periods",
        json={
            "run_id": run_id,
            "started_at": f"2026-12-01T10:{start}+00:00",
            "finished_at": f"2026-12-01T10:{finish}+00:00",
        },
    )


def model_call(client, claim_id, run_id, cost):
    client.post(
        f"/api/claims/{claim_id}/model-calls",
        json={"run_id": run_id, "input_tokens": 100, "output_tokens": 10, "cost": cost},
    )


def test_a_dispatch_works_claims_in_progress_and_waiting_oldest_first(client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    decide(client, "CLM-1002", "decline", 0)
    decide(client, "CLM-1003", "approve", 1250)
    client.post("/api/claims/CLM-1004/start", json={"thread_id": "t"})
    release(client, "CLM-1004")
    client.post("/api/claims/CLM-1004/start", json={"thread_id": "t"})
    release(client, "CLM-1004")

    queue = client.get("/api/claims").json()
    expected = [
        c["claim_id"]
        for c in sorted(queue, key=lambda c: c["submitted_on"])
        if c["status"] in ("in_progress", "waiting")
    ]
    run = new_dispatch()
    assert [c["claim_id"] for c in run["claims"]] == expected
    assert len(expected) == 23
    assert "CLM-1001" in expected
    for left_out in ("CLM-1002", "CLM-1003", "CLM-1004"):
        assert left_out not in expected
    assert run["kind"] == "dispatch"
    assert run["status"] == "running"
    assert run["concurrency"] == 3
    assert run["model"] == "openai/gpt-6-luna"
    assert run["reasoning_effort"] == "low"


def oldest_first(client):
    queue = client.get("/api/claims").json()
    return [c["claim_id"] for c in sorted(queue, key=lambda c: c["submitted_on"])]


@pytest.mark.parametrize("limit", [5, None, 99])
def test_a_dispatch_takes_at_most_its_limit_oldest_first(client, monkeypatch, limit):
    monkeypatch.setattr(agent_transport, "send", lambda payload: None)
    body = {"concurrency": 3, "max_claims": limit}
    assert client.post("/api/dispatches/start", json=body).status_code == 202
    run = client.get("/api/dispatches/latest").json()
    assert [c["claim_id"] for c in run["claims"]] == oldest_first(client)[:limit]


@pytest.mark.parametrize("body", [{"max_claims": 0}, {}])
def test_a_dispatchs_limit_is_a_number_from_1_or_null(client, body):
    refused = client.post("/api/dispatches/start", json={"concurrency": 3} | body)
    assert refused.status_code == 422
    assert client.get("/api/dispatches/latest").json() is None


def test_a_claim_being_resumed_doesnt_count_towards_the_limit(client):
    first, second, third = oldest_first(client)[:3]
    decide(client, first, "approve", 1250)
    client.post(f"/api/claims/{first}/send-back", json={"note": "Look again."})
    client.post(f"/api/claims/{first}/take", json={"taken_by": "resume"})
    run = new_dispatch(max_claims=2)
    assert [c["claim_id"] for c in run["claims"]] == [second, third]


def test_the_summary_cost_and_time_come_from_the_records(client):
    run_id = new_dispatch()["run_id"]
    decide(client, "CLM-1001", "approve", 420)
    decide(client, "CLM-1002", "decline", 0)
    decide(client, "CLM-1005", "refer", 0)
    decide(client, "CLM-1003", "approve", 1250)
    decide(client, "CLM-1006", "approve", 425)
    client.post("/api/claims/CLM-1006/payments", json={"amount": 425})
    for _ in range(2):
        client.post("/api/claims/CLM-1004/start", json={"thread_id": "t"})
        release(client, "CLM-1004")
    period(client, "CLM-1001", run_id, "00:00", "00:30")
    period(client, "CLM-1001", None, "05:00", "05:10")
    period(client, "CLM-1002", run_id, "00:10", "01:00")
    model_call(client, "CLM-1001", run_id, 0.01)
    model_call(client, "CLM-1001", run_id, 0.02)
    model_call(client, "CLM-1001", None, 0.5)
    model_call(client, "CLM-1002", run_id, 0.04)

    run = client.post(f"/api/runs/{run_id}/finish").json()
    assert run["status"] == "finished"
    assert run["finished_at"]
    summary = run["summary"]
    assert (summary["approved"], summary["declined"], summary["referred"]) == (3, 1, 1)
    assert summary["paid"] == [{"claim_id": "CLM-1006", "payout": 425}]
    assert summary["awaiting_signoff"] == [{"claim_id": "CLM-1003", "payout": 1250}]
    assert summary["needs_handler"] == ["CLM-1004"]
    assert "CLM-1001" in summary["in_progress"]
    assert "CLM-1007" in summary["not_started"]
    assert round(run["cost"], 2) == 0.07
    assert run["seconds"] == 60
    first = next(c for c in run["claims"] if c["claim_id"] == "CLM-1001")
    assert first["seconds"] == 30
    assert round(first["cost"], 2) == 0.03
    assert first["started_at"] == "2026-12-01T10:00:00+00:00"
    assert first["decision"]["payout"] == 420
    assert client.get(f"/api/runs/{run_id}").json() == run


def test_the_latest_dispatch(client):
    assert client.get("/api/dispatches/latest").json() is None
    new_dispatch()
    second = new_dispatch()
    assert client.get("/api/dispatches/latest").json()["run_id"] == second["run_id"]


def test_a_failed_run_stops_only_itself_and_stays_stopped(client):
    failed, going = new_dispatch()["run_id"], new_dispatch()["run_id"]
    stopped = client.post(f"/api/runs/{failed}/fail", json={"reason": "boom"}).json()
    assert (stopped["status"], stopped["stop_reason"]) == ("stopped", "boom")
    assert stopped["finished_at"]
    assert client.get(f"/api/runs/{going}").json()["status"] == "running"
    assert client.post(f"/api/runs/{failed}/finish").json() == stopped
    client.post(f"/api/runs/{going}/finish")
    again = client.post(f"/api/runs/{going}/fail", json={"reason": "late"}).json()
    assert (again["status"], again["stop_reason"]) == ("finished", None)


def test_only_work_that_is_going_has_a_heartbeat(client):
    run_id, round_id = new_dispatch()["run_id"], new_round()
    for path in (f"/api/runs/{run_id}", f"/api/rounds/{round_id}"):
        assert client.post(f"{path}/heartbeat").status_code == 200
        client.post(f"{path}/fail", json={"reason": "boom"})
        refused = client.post(f"{path}/heartbeat")
        assert refused.status_code == 409
        assert refused.json()["detail"].endswith("is stopped")
    assert client.post("/api/runs/99/heartbeat").status_code == 404


def test_an_unknown_run_is_a_404(client):
    assert client.get("/api/runs/99").status_code == 404
    assert client.post("/api/runs/99/finish").status_code == 404


def test_the_run_settings(client):
    assert client.get("/api/runs/settings").json() == {
        "max_concurrency": 25,
        "default_concurrency": 3,
        "default_max_claims": 5,
    }


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/dispatches/start", {"concurrency": 3, "max_claims": None}),
        (
            "/api/evaluations/start",
            {"concurrency": 3, "eval_set": "held_out", "tiny": True},
        ),
    ],
)
def test_a_handler_follows_the_run_a_start_names(monkeypatch, path, body):
    monkeypatch.setattr(agent_transport, "send", lambda payload: None)
    handler = TestClient(app, headers=headers())
    run_id = handler.post(path, json=body).json()["run_id"]
    run = handler.get(f"/api/runs/{run_id}").json()
    assert (run["run_id"], run["status"]) == (run_id, "running")
    assert run["claims"]
    for claim in run["claims"]:
        assert not {"handler", "right", "mistake_cost"} & set(claim)
    assert TestClient(app).get(f"/api/runs/{run_id}").status_code == 401
