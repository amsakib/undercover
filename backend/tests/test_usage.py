CALL = {"input_tokens": 10, "output_tokens": 2, "cost": 0.01}
PERIOD = {
    "started_at": "2026-12-01T10:00:00+00:00",
    "finished_at": "2026-12-01T10:00:30.5+00:00",
}


def test_record_a_model_call(client):
    response = client.post(
        "/api/claims/CLM-1001/model-calls", json={**CALL, "run_id": 3}
    )
    assert response.json() == {"status": "recorded"}
    with_no_run = client.post(
        "/api/claims/CLM-1001/model-calls", json={**CALL, "run_id": None}
    )
    assert with_no_run.status_code == 200


def test_record_a_work_period(client):
    response = client.post(
        "/api/claims/CLM-1001/work-periods", json={**PERIOD, "run_id": None}
    )
    assert response.json() == {"status": "recorded"}


def test_an_unknown_claim_is_a_404(client):
    for path, body in [("model-calls", CALL), ("work-periods", PERIOD)]:
        response = client.post(
            f"/api/claims/CLM-9999/{path}", json={**body, "run_id": 1}
        )
        assert response.status_code == 404


def test_the_run_is_required(client):
    for path, body in [("model-calls", CALL), ("work-periods", PERIOD)]:
        assert client.post(f"/api/claims/CLM-1001/{path}", json=body).status_code == 422
