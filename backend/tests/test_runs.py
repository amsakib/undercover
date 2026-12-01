from backend.tests.test_write import decide

SETTINGS = {"concurrency": 3, "model": "openai/gpt-6-luna", "reasoning_effort": "low"}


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
    run = client.post("/api/dispatches", json=SETTINGS).json()
    assert [c["claim_id"] for c in run["claims"]] == expected
    assert len(expected) == 22
    assert "CLM-1001" in expected
    for left_out in ("CLM-1002", "CLM-1003", "CLM-1004"):
        assert left_out not in expected
    assert run["kind"] == "dispatch"
    assert run["status"] == "running"
    assert run["concurrency"] == 3
    assert run["model"] == "openai/gpt-6-luna"
    assert run["reasoning_effort"] == "low"


def test_the_concurrency_is_from_1_to_25(client):
    for n in (0, 26):
        response = client.post("/api/dispatches", json={**SETTINGS, "concurrency": n})
        assert response.status_code == 422


def test_the_summary_cost_and_time_come_from_the_records(client):
    run_id = client.post("/api/dispatches", json=SETTINGS).json()["run_id"]
    decide(client, "CLM-1001", "approve", 420)
    decide(client, "CLM-1002", "decline", 0)
    decide(client, "CLM-1005", "refer", 0)
    decide(client, "CLM-1003", "approve", 1250)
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
    assert (summary["approved"], summary["declined"], summary["referred"]) == (2, 1, 1)
    assert summary["awaiting_signoff"] == [{"claim_id": "CLM-1003", "payout": 1250}]
    assert summary["needs_handler"] == ["CLM-1004"]
    assert "CLM-1001" in summary["in_progress"]
    assert "CLM-1006" in summary["in_progress"]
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
    client.post("/api/dispatches", json=SETTINGS)
    second = client.post("/api/dispatches", json=SETTINGS).json()
    assert client.get("/api/dispatches/latest").json()["run_id"] == second["run_id"]


def test_stopping_runs(client):
    first = client.post("/api/dispatches", json=SETTINGS).json()["run_id"]
    client.post(f"/api/runs/{first}/finish")
    second = client.post("/api/dispatches", json=SETTINGS).json()["run_id"]
    assert client.post("/api/runs/stop").json() == {"stopped": 1}
    assert client.get(f"/api/runs/{second}").json()["status"] == "stopped"
    assert client.get(f"/api/runs/{first}").json()["status"] == "finished"


def test_an_unknown_run_is_a_404(client):
    assert client.get("/api/runs/99").status_code == 404
    assert client.post("/api/runs/99/finish").status_code == 404


def test_the_run_settings(client):
    assert client.get("/api/runs/settings").json() == {
        "max_concurrency": 25,
        "default_concurrency": 3,
    }
