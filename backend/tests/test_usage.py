from fastapi.testclient import TestClient
from sqlalchemy import inspect, update

from backend.db import engine, engine_for
from backend.main import app
from backend.tables import work_started
from backend.tests.records import decide, minutes_ago, new_dispatch
from backend.tests.tokens import agent_headers, headers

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
    assert client.post("/api/claims/CLM-9999/work-started").status_code == 404
    assert client.get("/api/claims/CLM-9999/work").status_code == 404


def test_the_run_is_required(client):
    for path, body in [("model-calls", CALL), ("work-periods", PERIOD)]:
        assert client.post(f"/api/claims/CLM-1001/{path}", json=body).status_code == 422


def start(client, claim_id="CLM-1001"):
    """Have the agent start on a claim, as it does before its first step."""
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t"})
    client.post(f"/api/claims/{claim_id}/work-started")


def work(client, claim_id="CLM-1001"):
    return client.get(f"/api/claims/{claim_id}/work").json()


def test_a_claim_being_worked_says_since_when(client):
    run = new_dispatch(max_claims=2)
    start(client)
    since = work(client)["working_since"]
    assert since is not None
    claims = client.get(f"/api/runs/{run['run_id']}").json()["claims"]
    assert [c["working_since"] for c in claims] == [since, None]


def test_a_finished_work_period_ends_the_start(client):
    start(client)
    client.post("/api/claims/CLM-1001/model-calls", json={**CALL, "run_id": None})
    client.post("/api/claims/CLM-1001/work-periods", json={**PERIOD, "run_id": None})
    assert work(client) == {"working_since": None, "seconds": 30.5, "cost": 0.01}


def test_the_next_start_replaces_the_one_a_crash_left(client):
    start(client)
    long_ago = minutes_ago(60)
    with engine().begin() as conn:
        conn.execute(update(work_started).values(started_at=long_ago))
    assert work(client)["working_since"] == long_ago
    client.post("/api/claims/CLM-1001/work-started")
    assert work(client)["working_since"] > long_ago


def test_a_claim_that_isnt_in_progress_is_never_being_worked(client):
    start(client)
    decide(client, "CLM-1001", "decline", 0)
    assert work(client)["working_since"] is None


def test_only_the_agent_records_a_start_and_only_a_handler_reads_the_work():
    nobody = TestClient(app)
    started, read = "/api/claims/CLM-1001/work-started", "/api/claims/CLM-1001/work"
    assert nobody.post(started, headers=headers()).status_code == 401
    assert nobody.post(started, headers=agent_headers()).status_code == 200
    assert nobody.get(read, headers=agent_headers()).status_code == 401
    assert nobody.get(read, headers=headers()).status_code == 200


def test_a_database_from_before_gets_the_table_of_starts(client):
    decide(client, "CLM-1001", "decline", 0)
    before = client.get("/api/claims").json()
    work_started.drop(engine())
    engine_for.cache_clear()
    assert inspect(engine()).has_table("work_started")
    assert client.get("/api/claims").json() == before
