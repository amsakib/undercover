"""One run at a time: what a start is refused for, work the agent went quiet on, and
what's undone when the agent doesn't take a start or a review."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from backend import agent_transport
from backend.agent_transport import AgentError, Refused, Unknown, Unreachable
from backend.db import engine
from backend.evaluation_records import create_evaluation
from backend.routers import rounds as rounds_router
from backend.routers import runs as runs_router
from backend.schemas import EvaluationStart
from backend.tables import rounds, runs, work_lock
from backend.tests.records import new_dispatch, new_evaluation, new_round

DISPATCH = ("/api/dispatches/start", {"concurrency": 3, "max_claims": None})
EVALUATION = (
    "/api/evaluations/start",
    {"concurrency": 5, "eval_set": "held_out", "tiny": True},
)
ROUND = ("/api/rounds/start", None)
STARTS = [DISPATCH, EVALUATION, ROUND]
WORK = [
    (new_dispatch, "A dispatch is running"),
    (new_evaluation, "An evaluation is running"),
    (new_round, "Round 1 is running"),
]
RECIPE = {"kind": "recipe", "recipe": "Try one thing.", "reason": "Smaller steps."}
QUIET = "The agent stopped answering"
NOT_TAKEN = [
    (Refused("The agent is closing"), 409, "The agent is closing"),
    (Unreachable("refused"), 503, "The agent's service is not running"),
    (AgentError("boom"), 502, "The agent answered with an error: boom"),
]


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """The payloads the agent was sent, all accepted."""
    payloads = []
    monkeypatch.setattr(agent_transport, "send", payloads.append)
    return payloads


def start(client, path_and_body):
    path, body = path_and_body
    return client.post(path, json=body)


def failing(monkeypatch, error, meanwhile=lambda: None):
    """Have asking the agent fail, after something else happens."""

    def send(payload):
        meanwhile()
        raise error

    monkeypatch.setattr(agent_transport, "send", send)


def waiting_round(client):
    """A round with a proposal waiting for a handler."""
    round_id = new_round()
    client.post(f"/api/rounds/{round_id}/proposal", json=RECIPE)
    return round_id


def last_heard(table, minutes_ago):
    at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    with engine().begin() as conn:
        conn.execute(update(table).values(heard_at=at.isoformat(timespec="seconds")))


def all_runs(client):
    """Every run: the latest dispatch, and the evaluations, newest first."""
    latest = client.get("/api/dispatches/latest").json()
    return ([latest] if latest else []) + client.get("/api/evaluations").json()


def newest(client, path_and_body):
    """The run or the round the last start created."""
    if path_and_body is ROUND:
        return client.get("/api/rounds").json()[0]
    return max(all_runs(client), key=lambda run: run["run_id"])


@pytest.mark.parametrize("starting", STARTS)
@pytest.mark.parametrize(("create", "going"), WORK)
def test_a_start_is_refused_naming_what_is_going(client, sent, starting, create, going):
    create()
    refused = start(client, starting)
    assert refused.status_code == 409
    assert refused.json()["detail"] == going
    assert sent == []
    assert len(all_runs(client)) + len(client.get("/api/rounds").json()) == 1


def test_a_round_waiting_for_a_review_blocks_only_another_round(client):
    waiting_round(client)
    for starting in (DISPATCH, EVALUATION):
        assert start(client, starting).status_code == 202
        run_id = newest(client, starting)["run_id"]
        client.post(f"/api/runs/{run_id}/fail", json={"reason": "boom"})
    refused = start(client, ROUND)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Round 1 is open"


def test_a_review_is_refused_while_a_dispatch_is_going(client, sent):
    round_id = waiting_round(client)
    new_dispatch()
    refused = client.post(f"/api/rounds/{round_id}/approve")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "A dispatch is running"
    found = client.get(f"/api/rounds/{round_id}").json()
    assert (found["stage"], found["decisions"]) == ("awaiting_recipe", [])
    assert sent == []


@pytest.mark.parametrize("pair", [(DISPATCH, DISPATCH), (DISPATCH, ROUND)])
def test_two_starts_at_once_leave_one_going(client, monkeypatch, sent, pair):
    """Both ask at the same moment, and whichever gets in stays a while before it
    writes what it starts."""
    together = threading.Barrier(2, timeout=10)
    make_way = runs_router.make_way

    def meeting(conn):
        together.wait()
        make_way(conn)
        time.sleep(0.2)

    for router in (runs_router, rounds_router):
        monkeypatch.setattr(router, "make_way", meeting)
    with ThreadPoolExecutor(2) as threads:
        answers = list(threads.map(lambda starting: start(client, starting), pair))
    assert sorted(a.status_code for a in answers) == [202, 409]
    going = all_runs(client) + client.get("/api/rounds").json()
    assert len(going) == 1
    assert len(sent) == 1


@pytest.mark.parametrize("starting", STARTS)
@pytest.mark.parametrize("create", [new_dispatch, new_evaluation])
def test_a_run_quiet_for_five_minutes_makes_way(client, starting, create):
    quiet = create()["run_id"]
    last_heard(runs, 4)
    assert start(client, starting).status_code == 409
    last_heard(runs, 6)
    assert start(client, starting).status_code == 202
    found = client.get(f"/api/runs/{quiet}").json()
    assert (found["status"], found["stop_reason"]) == ("stopped", QUIET)


def test_a_quiet_round_makes_way_and_stops_with_its_evaluation(client):
    round_id = new_round()
    settings = EvaluationStart(concurrency=5, eval_set="held_out", tiny=False)
    with engine().begin() as conn:
        run_id = create_evaluation(conn, 1, settings, round_id)
    last_heard(rounds, 4)
    assert start(client, DISPATCH).json()["detail"] == "Round 1 is running"
    last_heard(rounds, 6)
    assert start(client, DISPATCH).status_code == 202
    found = client.get(f"/api/rounds/{round_id}").json()
    assert (found["stage"], found["stop_reason"]) == ("stopped", QUIET)
    evaluation = client.get(f"/api/runs/{run_id}").json()
    assert (evaluation["status"], evaluation["stop_reason"]) == ("stopped", QUIET)


@pytest.mark.parametrize(
    ("table", "create", "path"),
    [
        (runs, lambda: new_dispatch()["run_id"], "/api/runs/1/heartbeat"),
        (rounds, new_round, "/api/rounds/1/heartbeat"),
    ],
)
def test_work_the_app_hears_from_is_not_quiet(client, table, create, path):
    create()
    last_heard(table, 6)
    assert client.post(path).status_code == 200
    assert start(client, DISPATCH).status_code == 409


def test_the_five_minutes_count_from_a_review(client):
    round_id = waiting_round(client)
    last_heard(rounds, 60)
    assert client.post(f"/api/rounds/{round_id}/approve").status_code == 202
    refused = start(client, DISPATCH)
    assert refused.status_code == 409
    assert refused.json()["detail"] == f"Round {round_id} is running"


@pytest.mark.parametrize("starting", STARTS)
@pytest.mark.parametrize("outcome", NOT_TAKEN)
def test_a_start_the_agent_didnt_take_is_stopped_with_the_reason(
    client, monkeypatch, starting, outcome
):
    error, status, detail = outcome
    with monkeypatch.context() as patch:
        failing(patch, error)
        answer = start(client, starting)
    assert (answer.status_code, answer.json()["detail"]) == (status, detail)
    found = newest(client, starting)
    assert found.get("status", found.get("stage")) == "stopped"
    assert found["stop_reason"] == detail
    assert found["finished_at"]
    assert start(client, starting).status_code == 202


@pytest.mark.parametrize(
    "review", [("approve", None), ("reject", {"reason": "Too long."})]
)
@pytest.mark.parametrize("outcome", NOT_TAKEN)
def test_a_review_the_agent_didnt_take_waits_again(
    client, monkeypatch, sent, review, outcome
):
    path, body = review
    error, status, _ = outcome
    round_id = waiting_round(client)
    before = client.get(f"/api/rounds/{round_id}").json()
    with monkeypatch.context() as patch:
        failing(patch, error)
        answer = client.post(f"/api/rounds/{round_id}/{path}", json=body)
    assert answer.status_code == status
    after = client.get(f"/api/rounds/{round_id}").json()
    for name in ("stage", "proposal", "decisions"):
        assert after[name] == before[name]
    again = client.post(f"/api/rounds/{round_id}/{path}", json=body)
    assert again.status_code == 202
    [kept] = client.get(f"/api/rounds/{round_id}").json()["decisions"]
    assert sent == [
        {
            "operation": "carry_round_on",
            "round_id": round_id,
            "proposal_id": kept["decision_id"],
        }
    ]


@pytest.mark.parametrize("starting", STARTS)
def test_a_start_the_agent_may_have_taken_stands(client, monkeypatch, starting):
    failing(monkeypatch, Unknown("timed out"))
    assert start(client, starting).status_code == 504
    found = newest(client, starting)
    assert found.get("status", found.get("stage")) in ("running", "first_evaluations")
    assert found["stop_reason"] is None


def test_a_review_the_agent_may_have_taken_stands(client, monkeypatch):
    round_id = waiting_round(client)
    failing(monkeypatch, Unknown("timed out"))
    assert client.post(f"/api/rounds/{round_id}/approve").status_code == 504
    found = client.get(f"/api/rounds/{round_id}").json()
    assert found["stage"] == "improver_working"
    assert found["proposal"] is None
    assert found["decisions"][0]["decision"] == "approved"


@pytest.mark.parametrize("path", ["start", "1/approve"])
def test_a_round_stopped_while_the_agent_is_asked_stays_stopped(
    client, monkeypatch, path
):
    if path != "start":
        waiting_round(client)
    failing(
        monkeypatch, Unreachable("refused"), lambda: client.post("/api/rounds/1/stop")
    )
    assert client.post(f"/api/rounds/{path}").status_code == 503
    found = client.get("/api/rounds/1").json()
    assert found["stage"] == "stopped"
    assert found["stop_reason"] == "Stopped by Dana Whitfield"
    assert found["proposal"] is None


@pytest.mark.parametrize("starting", [*STARTS, ("/api/rounds/1/approve", None)])
def test_nothing_is_held_while_the_agent_is_asked(client, monkeypatch, starting):
    """Another connection can take the lock, and the request holds only its own."""
    if starting not in STARTS:
        waiting_round(client)
    held = []

    def send(payload):
        held.append(engine().pool.checkedout())  # type: ignore[attr-defined]
        with engine().begin() as conn:
            conn.execute(update(work_lock).values(taken_at="Taken"))

    monkeypatch.setattr(agent_transport, "send", send)
    assert start(client, starting).status_code == 202
    assert held == [1]
