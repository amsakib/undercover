"""Stopping a claim or a dispatch and resuming it: what takes effect when, what each
record says afterwards, and who may ask."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, update

from backend import agent_transport
from backend.db import engine, engine_for
from backend.main import app
from backend.tables import claim_stops, claims, runs
from backend.tests.records import (
    at_once,
    calculated,
    decide,
    minutes_ago,
    new_dispatch,
    new_evaluation,
    record,
)
from backend.tests.tokens import MARCUS, agent_headers, headers

DANAS = "Stopped by Dana Whitfield"
DISPATCH = {"concurrency": 3, "max_claims": None}


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """The payloads the agent was sent, all accepted."""
    payloads = []
    monkeypatch.setattr(agent_transport, "send", payloads.append)
    return payloads


def unreachable(payload):
    raise agent_transport.Unreachable("refused")


def started(client, *claim_ids):
    for claim_id in claim_ids:
        client.post(f"/api/claims/{claim_id}/start", json={"thread_id": "t"})


def ids(run):
    return [c["claim_id"] for c in run["claims"]]


def found(client, claim_id):
    return client.get(f"/api/claims/{claim_id}").json()


def told_to_stop(client, claim_id):
    return client.get(f"/api/claims/{claim_id}/stop").json()["stop"]


def take(client, claim_id, taken_by):
    return client.post(f"/api/claims/{claim_id}/take", json={"taken_by": taken_by})


def agent_went_quiet():
    with engine().begin() as conn:
        conn.execute(update(runs).values(heard_at=minutes_ago(6)))


def waiting_stops():
    with engine().connect() as conn:
        return list(conn.scalars(select(claim_stops.c.claim_id)))


@pytest.fixture
def stopped(client):
    """A claim stopped with nothing working on it."""
    started(client, "CLM-1001")
    client.post("/api/claims/CLM-1001/stop")
    return "CLM-1001"


@pytest.fixture
def stopping_run(client):
    """A dispatch of five being stopped: its first claim is decided, two are being
    worked and two are waiting."""
    run = new_dispatch(max_claims=5)
    first, *working = ids(run)[:3]
    decide(client, first, "decline", 0)
    started(client, *working)
    client.post(f"/api/dispatches/{run['run_id']}/stop")
    return client.get(f"/api/runs/{run['run_id']}").json()


def test_a_claim_being_worked_stops_once_the_agent_says_so(client):
    claim_id = ids(new_dispatch())[0]
    started(client, claim_id)
    assert not told_to_stop(client, claim_id)
    asked = client.post(f"/api/claims/{claim_id}/stop").json()
    assert (asked["status"], asked["stopping"]) == ("in_progress", True)
    assert told_to_stop(client, claim_id)

    done = client.post(f"/api/claims/{claim_id}/stopped").json()
    assert (done["status"], done["stopping"]) == ("stopped", False)
    assert (done["attempts"], done["thread_id"]) == (0, "t")
    assert client.post(f"/api/claims/{claim_id}/stopped").json() == done
    last = client.get(f"/api/claims/{claim_id}/steps").json()[-1]
    assert (last["kind"], last["text"]) == ("stopped", DANAS)
    assert waiting_stops() == []


def test_asking_twice_names_who_asked_last(client):
    claim_id = ids(new_dispatch())[0]
    started(client, claim_id)
    client.post(f"/api/claims/{claim_id}/stop")
    client.post(f"/api/claims/{claim_id}/stop", headers=headers(MARCUS))
    client.post(f"/api/claims/{claim_id}/stopped")
    last = client.get(f"/api/claims/{claim_id}/steps").json()[-1]
    assert last["text"] == "Stopped by Marcus Oyelaran"


def test_a_claim_no_agent_is_on_stops_at_once(client):
    run = new_dispatch()
    claim_id = ids(run)[0]
    started(client, claim_id)
    client.post(f"/api/runs/{run['run_id']}/fail", json={"reason": "boom"})
    claim = client.post(f"/api/claims/{claim_id}/stop").json()
    assert (claim["status"], claim["stopping"]) == ("stopped", False)
    assert told_to_stop(client, claim_id)
    assert waiting_stops() == []


def test_only_a_claim_in_progress_is_stopped(client):
    assert client.post("/api/claims/CLM-1001/stop").status_code == 409
    decide(client, "CLM-1001", "decline", 0)
    refused = client.post("/api/claims/CLM-1001/stop")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Claim CLM-1001 is decided, not in_progress"
    assert client.post("/api/claims/CLM-9999/stop").status_code == 404


def test_an_evaluations_copy_isnt_stopped(client):
    copy = new_evaluation()["claims"][0]["claim_id"]
    started(client, copy)
    refused = client.post(f"/api/claims/{copy}/stop")
    assert refused.status_code == 409
    assert "evaluation's copy" in refused.json()["detail"]


def test_nothing_is_stopped_that_nobody_asked_to_stop(client):
    started(client, "CLM-1001")
    claim = client.post("/api/claims/CLM-1001/stopped").json()
    assert claim["status"] == "in_progress"


@pytest.mark.parametrize(("failures", "status"), [(1, "stopped"), (2, "needs_handler")])
def test_a_claim_that_fails_while_stopping(client, failures, status):
    claim_id = ids(new_dispatch())[0]
    for _ in range(failures - 1):
        started(client, claim_id)
        client.post(f"/api/claims/{claim_id}/release", json={"reason": "It broke."})
    started(client, claim_id)
    client.post(f"/api/claims/{claim_id}/stop")
    client.post(f"/api/claims/{claim_id}/release", json={"reason": "It broke."})
    claim = found(client, claim_id)
    assert (claim["status"], claim["attempts"]) == (status, failures)


def test_a_claim_decided_while_stopping_is_decided_and_its_stop_forgotten(client):
    run = new_dispatch()
    claim_id = ids(run)[0]
    started(client, claim_id)
    client.post(f"/api/claims/{claim_id}/stop")
    calculated(claim_id, 1250.0)
    client.post(f"/api/claims/{claim_id}/decision", json=record(payout=1250.0))
    client.post(f"/api/runs/{run['run_id']}/finish")
    assert found(client, claim_id)["status"] == "awaiting_signoff"
    assert waiting_stops() == []


def test_a_claim_sent_back_after_a_late_stop_is_worked_again(client):
    claim_id = ids(new_dispatch())[0]
    started(client, claim_id)
    client.post(f"/api/claims/{claim_id}/stop")
    calculated(claim_id, 1250.0)
    client.post(f"/api/claims/{claim_id}/decision", json=record(payout=1250.0))
    client.post(f"/api/claims/{claim_id}/send-back", json={"note": "Look again."})
    take(client, claim_id, "resume")
    assert not told_to_stop(client, claim_id)


def test_a_stopping_dispatch_is_still_running_and_starts_nothing(client, stopping_run):
    run = stopping_run
    assert (run["status"], run["stopping"]) == ("running", True)
    assert run["stop_reason"] == DANAS
    _, *working, waiting, _ = ids(run)
    by_id = {c["claim_id"]: c for c in run["claims"]}
    for claim_id in working:
        assert by_id[claim_id]["stopping"]
        assert told_to_stop(client, claim_id)
    assert not by_id[waiting]["stopping"]

    refused = client.post(f"/api/claims/{waiting}/start", json={"thread_id": "t"})
    assert refused.status_code == 409
    assert DANAS in refused.json()["detail"]
    assert found(client, waiting)["status"] == "waiting"
    for path, body in (
        ("/api/dispatches/start", DISPATCH),
        (f"/api/dispatches/{run['run_id']}/resume", None),
    ):
        again = client.post(path, json=body)
        assert again.status_code == 409
        assert again.json()["detail"] == "A dispatch is running"


def test_a_dispatch_ends_as_stopped_when_the_agent_lets_go(client, stopping_run):
    run = client.post(f"/api/runs/{stopping_run['run_id']}/finish").json()
    assert (run["status"], run["stopping"]) == ("stopped", False)
    assert run["stop_reason"] == DANAS
    assert run["finished_at"]
    decided, *working = ids(run)[:3]
    assert found(client, decided)["status"] == "decided"
    summary = run["summary"]
    assert summary["stopped"] == working
    assert summary["in_progress"] == []
    assert summary["not_started"] == ids(run)[3:]
    assert run["unfinished"] == ids(run)[1:]


def test_a_dispatch_done_before_its_stop_took_effect_is_finished(client):
    run = new_dispatch(max_claims=1)
    started(client, ids(run)[0])
    client.post(f"/api/dispatches/{run['run_id']}/stop")
    decide(client, ids(run)[0], "decline", 0)
    done = client.post(f"/api/runs/{run['run_id']}/finish").json()
    assert (done["status"], done["stop_reason"]) == ("finished", None)
    assert done["unfinished"] == []


def test_stopping_one_claim_leaves_its_dispatch_to_finish(client):
    run = new_dispatch(max_claims=2)
    stopping, other = ids(run)
    started(client, stopping)
    client.post(f"/api/claims/{stopping}/stop")
    decide(client, other, "decline", 0)
    done = client.post(f"/api/runs/{run['run_id']}/finish").json()
    assert (done["status"], done["stop_reason"]) == ("finished", None)
    assert done["summary"]["stopped"] == [stopping]


def test_a_stopping_dispatch_the_agent_went_quiet_on(client, stopping_run):
    agent_went_quiet()
    run_id = stopping_run["run_id"]
    assert client.get(f"/api/runs/{run_id}").json()["stopping"] is False
    assert client.post("/api/dispatches/start", json=DISPATCH).status_code == 202
    run = client.get(f"/api/runs/{run_id}").json()
    assert (run["status"], run["stop_reason"]) == ("stopped", DANAS)
    assert run["summary"]["stopped"] == ids(run)[1:3]


def test_a_dispatch_already_quiet_stops_at_once(client):
    run = new_dispatch()
    started(client, ids(run)[0])
    agent_went_quiet()
    done = client.post(f"/api/dispatches/{run['run_id']}/stop").json()
    assert (done["status"], done["stop_reason"]) == ("stopped", DANAS)
    assert done["summary"]["stopped"] == ids(run)[:1]


def test_a_dispatch_that_fails_while_stopping_keeps_the_handlers_reason(
    client, stopping_run
):
    path = f"/api/runs/{stopping_run['run_id']}/fail"
    run = client.post(path, json={"reason": "boom"}).json()
    assert (run["status"], run["stop_reason"]) == ("stopped", DANAS)
    assert run["summary"]["in_progress"] == []


def test_only_a_running_dispatch_is_stopped(client):
    run_id = new_dispatch()["run_id"]
    client.post(f"/api/runs/{run_id}/finish")
    refused = client.post(f"/api/dispatches/{run_id}/stop")
    assert refused.status_code == 409
    assert refused.json()["detail"] == f"Run {run_id} is finished"
    evaluation = new_evaluation()["run_id"]
    assert client.post(f"/api/dispatches/{evaluation}/stop").status_code == 409
    assert client.post("/api/dispatches/99/stop").status_code == 404


def test_a_new_dispatch_leaves_stopped_claims_alone(client, stopped):
    assert stopped not in ids(new_dispatch())


def test_a_dispatch_is_resumed_with_only_its_unfinished_claims(
    client, sent, stopping_run
):
    run_id = stopping_run["run_id"]
    client.post(f"/api/runs/{run_id}/finish")
    resumed = client.post(f"/api/dispatches/{run_id}/resume")
    assert resumed.status_code == 202
    latest = client.get("/api/dispatches/latest").json()
    assert latest["run_id"] == resumed.json()["run_id"] != run_id
    assert ids(latest) == ids(stopping_run)[1:]
    assert latest["concurrency"] == stopping_run["concurrency"]
    assert sent == [{"operation": "work_run", "run_id": latest["run_id"]}]
    taken = take(client, ids(latest)[0], "dispatch").json()
    assert (taken["status"], taken["being_resumed"]) == ("in_progress", False)
    assert not told_to_stop(client, taken["claim_id"])


def test_a_stopping_dispatch_takes_none_of_its_stopped_claims(client, stopping_run):
    client.post(f"/api/runs/{stopping_run['run_id']}/finish")
    run_id = client.post(f"/api/dispatches/{stopping_run['run_id']}/resume").json()[
        "run_id"
    ]
    client.post(f"/api/dispatches/{run_id}/stop")
    claim_id = ids(stopping_run)[1]
    assert take(client, claim_id, "dispatch").status_code == 409
    assert found(client, claim_id)["status"] == "stopped"
    assert take(client, claim_id, "resume").status_code == 200
    assert not told_to_stop(client, claim_id)


def test_only_the_latest_dispatch_with_claims_left_is_resumed(client):
    first, second = new_dispatch(max_claims=1), new_dispatch(max_claims=1)
    decide(client, ids(second)[0], "decline", 0)
    for run in (first, second):
        client.post(f"/api/runs/{run['run_id']}/finish")
    for run, reason in (
        (first, "Run 1 is not the latest dispatch"),
        (second, "Dispatch 2 has no claims left to work"),
    ):
        refused = client.post(f"/api/dispatches/{run['run_id']}/resume")
        assert refused.status_code == 409
        assert refused.json()["detail"] == reason


def test_a_stopped_claim_is_carried_on(client, sent, stopped):
    assert client.post(f"/api/claims/{stopped}/resume").status_code == 202
    assert sent == [{"operation": "carry_claim_on", "claim_id": stopped}]
    claim = take(client, stopped, "resume").json()
    assert (claim["status"], claim["being_resumed"]) == ("in_progress", True)
    assert (claim["attempts"], claim["thread_id"]) == (0, "t")


def test_only_a_stopped_claim_is_carried_on(client, sent):
    started(client, "CLM-1001")
    for claim_id in ("CLM-1001", "CLM-1002"):
        assert client.post(f"/api/claims/{claim_id}/resume").status_code == 409
    assert sent == []


def test_a_claim_being_resumed_can_be_stopped_again(client, stopped):
    take(client, stopped, "resume")
    assert client.post(f"/api/claims/{stopped}/stop").json()["stopping"] is True
    assert client.post("/api/dispatches/start", json=DISPATCH).status_code == 202
    assert told_to_stop(client, stopped)
    client.post(f"/api/claims/{stopped}/stopped")
    assert found(client, stopped)["status"] == "stopped"


def test_a_resume_that_died_with_a_stop_waiting_is_settled_by_the_next_start(
    client, stopped
):
    take(client, stopped, "resume")
    client.post(f"/api/claims/{stopped}/stop")
    with engine().begin() as conn:
        conn.execute(update(claims).values(resume_heard_at=minutes_ago(6)))
    client.post("/api/dispatches/start", json=DISPATCH)
    assert found(client, stopped)["status"] == "stopped"
    assert stopped not in ids(client.get("/api/dispatches/latest").json())


def test_resumes_the_agent_cant_be_asked_for_change_nothing(
    client, monkeypatch, stopping_run
):
    client.post(f"/api/runs/{stopping_run['run_id']}/finish")
    before = client.get("/api/claims").json()
    monkeypatch.setattr(agent_transport, "send", unreachable)
    claim_id = ids(stopping_run)[1]
    for path in (
        f"/api/claims/{claim_id}/resume",
        f"/api/dispatches/{stopping_run['run_id']}/resume",
    ):
        refused = client.post(path)
        assert refused.status_code == 503
        assert refused.json()["detail"] == "The agent's service is not running"
    assert client.get("/api/claims").json() == before
    latest = client.get("/api/dispatches/latest").json()
    assert latest["unfinished"] == ids(stopping_run)[1:]


def test_a_stopped_claim_is_taken_once(client, monkeypatch, stopped):
    codes = at_once(
        monkeypatch,
        [
            lambda: take(client, stopped, "resume").status_code,
            lambda: take(client, stopped, "dispatch").status_code,
        ],
    )
    assert sorted(codes) == [200, 409]


AGENT_ROUTES = [
    ("GET", "/api/claims/CLM-1001/stop"),
    ("POST", "/api/claims/CLM-1001/stopped"),
]


@pytest.mark.parametrize(("method", "path"), AGENT_ROUTES)
def test_the_agents_side_of_a_stop_needs_its_key(method, path):
    nobody = TestClient(app)
    assert nobody.request(method, path, headers=headers()).status_code == 401
    assert nobody.request(method, path, headers=agent_headers()).status_code == 200


def test_any_handler_can_stop_and_resume(client):
    run = new_dispatch()
    started(client, ids(run)[0])
    marcus = TestClient(app, headers=headers(MARCUS))
    assert marcus.post(f"/api/claims/{ids(run)[0]}/stop").status_code == 200
    stopped = marcus.post(f"/api/dispatches/{run['run_id']}/stop")
    assert stopped.json()["stop_reason"] == "Stopped by Marcus Oyelaran"
    client.post(f"/api/runs/{run['run_id']}/finish")
    assert marcus.post(f"/api/claims/{ids(run)[0]}/resume").status_code == 202
    resumed = marcus.post(f"/api/dispatches/{run['run_id']}/resume")
    assert resumed.status_code == 202


def test_a_database_from_before_stops_gets_their_table(client):
    decide(client, "CLM-1001", "decline", 0)
    before = client.get("/api/claims").json()
    claim_stops.drop(engine())
    engine_for.cache_clear()
    assert inspect(engine()).has_table("claim_stops")
    assert client.get("/api/claims").json() == before
