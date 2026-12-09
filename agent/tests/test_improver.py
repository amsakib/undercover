"""The improver: a round's first evaluations, its proposals waiting for a
handler, the rule's verdict, the round's limits, and a round surviving a
restart. Every test runs on scripted models, a stub judge and the checkpointer in
memory."""

import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy import func, select

from agent import api, connections, dispatcher, harness, improver, improver_api, service
from agent.tests.stubs import COST, USAGE, approval, call, decision, declines
from backend import agent_service
from backend.db import engine
from backend.main import app
from backend.round_records import version_scores
from backend.tables import model_calls, runs
from backend.tests.tokens import DANA, MARCUS, headers

DATA = Path(__file__).parent.parent.parent / "data"
KEYS = [
    *json.loads((DATA / "evals" / "decisions.json").read_text()),
    *json.loads((DATA / "evals" / "held_out_decisions.json").read_text()),
]
ANSWERS = {k["claim_id"]: k for k in KEYS}
HELD_OUT = json.loads((DATA / "evals" / "held_out_decisions.json").read_text())
WAIT = 60


class Script(BaseChatModel):
    """The improver's model: scripted replies, where a callable is called for its
    reply, and every input it was given."""

    replies: Iterator[Any]
    seen: list[list[Any]] = []

    @property
    def _llm_type(self):
        return "script"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        reply = next(self.replies)
        if callable(reply):
            reply = reply()
        message = AIMessage.model_validate(reply).model_copy(
            update={
                "usage_metadata": USAGE,
                "response_metadata": {"token_usage": {"cost": COST}},
            }
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def last_input(self) -> str:
        return "\n".join(str(m.content) for m in self.seen[-1])


class Answers(BaseChatModel):
    """A claim agent that records the handlers' own answer for each claim."""

    @property
    def _llm_type(self):
        return "answers"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        asked = next(m for m in messages if isinstance(m, HumanMessage))
        key = ANSWERS[re.findall(r"CLM-\d+", str(asked.content))[0]]
        record = {"section": key["reference"], "reason": key["reason"]}
        answer = (
            approval(key["payout"], **record)
            if key["decision"] == "approve"
            else (decision(key["decision"], key["payout"], **record),)
        )
        script = (*answer, AIMessage(content="Decided."))
        scripted = script[sum(isinstance(m, ToolMessage) for m in messages)]
        reply = scripted(messages) if callable(scripted) else scripted
        message = reply.model_copy(
            update={
                "usage_metadata": USAGE,
                "response_metadata": {"token_usage": {"cost": COST}},
            }
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


def models(monkeypatch, *replies, claims: Callable[[], BaseChatModel] = declines):
    """Script the improver, at medium effort; version 1's claim agents, at low,
    decline; a version at no effort gets every claim right."""
    script = Script(replies=iter(replies), seen=[])

    def chat_model(model, effort):
        if effort == "medium":
            return script
        if effort == "none":
            return Answers()
        return claims()

    monkeypatch.setattr(connections, "chat_model", chat_model)
    return script


@pytest.fixture
def graded(monkeypatch):
    """With an OpenRouter key, the stub judge grades every evaluation."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")


def handler(email=DANA):
    return TestClient(app, headers=headers(email))


def change(reason="Spell out the waiting periods.", effort="none", model=None):
    return call(
        "propose_change",
        {
            "instructions": api.version(1)["instructions"] + "\nCheck every receipt.",
            "model": model or "openai/gpt-6-luna",
            "reasoning_effort": effort,
            "reason": reason,
        },
        "c1",
    )


def recipe_change():
    return call(
        "propose_recipe",
        {"recipe": "## Recipe 2\nTry one thing.", "reason": "Smaller steps."},
        "r1",
    )


def done(text="That's this round done."):
    return AIMessage(content=text)


def current() -> int:
    return handler().get("/api/configuration").json()["current"]


def version_of(number: int) -> dict[str, Any]:
    found = handler().get("/api/configuration").json()["versions"]
    return next(v for v in found if v["version"] == number)


def latest_round() -> dict[str, Any]:
    return api.request("GET", "/rounds")[0]


def set_settings(**changes):
    found = handler().get("/api/settings").json()["settings"]
    for name, value in changes.items():
        if isinstance(value, dict):
            found[name] = {**found[name], **value}
        else:
            found[name] = value
    assert handler().post("/api/settings", json=found).status_code == 200


def round_runs(round_id):
    with engine().connect() as conn:
        rows = conn.execute(
            select(runs).where(runs.c.round_id == round_id).order_by(runs.c.run_id)
        )
        return [dict(row._mapping) for row in rows]


def finish_work():
    service.app.state.workers.runs.submit(lambda: None).result(WAIT)


@contextmanager
def service_running():
    """The agent's service, with the backend reaching it in-process, once its
    startup has run."""

    with TestClient(service.app) as agent:

        def start(path, body):
            response = agent.post(path, json=body)
            if response.status_code == 409:
                raise HTTPException(409, response.json()["detail"])
            response.raise_for_status()

        real = agent_service.start
        agent_service.start = start
        try:
            service.app.state.workers.resumes.submit(lambda: None).result(WAIT)
            yield agent
        finally:
            agent_service.start = real


def test_a_round_first_evaluates_the_current_version_once(monkeypatch):
    stages = []
    record_stage = improver_api.record_stage

    def recording(round_id, stage, progress):
        stages.append((stage, progress))
        record_stage(round_id, stage, progress)

    monkeypatch.setattr(improver_api, "record_stage", recording)
    seen_runs = []

    def first_call():
        seen_runs.extend(round_runs(latest_round()["round_id"]))
        return done("Nothing to change yet.")

    models(monkeypatch, first_call, done("Nothing to change."))
    improver.start_round("HND-01")
    assert [r["eval_set"] for r in seen_runs] == ["evaluation", "held_out", "held_out"]
    assert {r["version"] for r in seen_runs} == {1}
    assert stages[:3] == [
        ("first_evaluations", 1),
        ("first_evaluations", 2),
        ("first_evaluations", 3),
    ]
    first = latest_round()
    assert first["stage"] == "finished"
    assert first["version_tried"] is None

    improver.start_round("HND-01")
    second = latest_round()
    assert second["round_id"] != first["round_id"]
    assert round_runs(second["round_id"]) == []


def test_only_one_round_is_open_at_a_time():
    improver_api.create_round("HND-01")
    with pytest.raises(api.Refused, match="is open"):
        improver_api.create_round("HND-01")
    assert handler().post("/api/rounds/start").status_code == 409


def test_read_results_holds_what_the_improver_needs_and_no_held_out_answers(
    monkeypatch, graded
):
    script = models(monkeypatch, call("read_results"), done())
    improver.start_round("HND-01")
    shown = str(next(m for m in script.seen[-1] if isinstance(m, ToolMessage)).content)
    found = json.loads(shown)
    assert found["current_version"]["version"] == 1
    assert "## Your goal" in found["current_version"]["instructions"]
    assert set(found["scores"]) == {"evaluation", "held_out"}
    assert found["scores"]["held_out"]["accuracy"] is not None
    wrong = found["evaluation_set"]["wrong"]
    assert wrong
    first = wrong[0]
    assert first["handler"]["reason"]
    assert first["handler"]["reference"]
    assert first["agent"]["decision"] == "decline"
    assert set(first["judge"]) == {"grade", "letter", "same_grounds", "same_section"}
    assert len(found["evaluation_set"]["explained_least_well"]) <= 5
    assert found["earlier_rounds"] == []
    assert found["objectives_on_the_held_out_set"] == {"accuracy": 0.6, "grade": 1.0}
    assert found["rule"]
    assert found["spending_left"] > 0
    assert found["models_allowed"][0]["model"] == "openai/gpt-6-luna"
    for key in HELD_OUT:
        assert key["claim_id"] not in shown
        assert key["reason"] not in shown


def test_an_approved_change_is_saved_evaluated_and_kept_by_the_rule(
    monkeypatch, graded
):
    set_settings(tolerance={"seconds_per_claim": 10.0})
    models(monkeypatch, call("read_results"), change(), call("run_evaluation"), done())
    improver.start_round("HND-01")
    waiting = latest_round()
    assert waiting["stage"] == "awaiting_change"
    assert waiting["proposal"]["reasoning_effort"] == "none"
    assert waiting["proposal"]["diff"]
    assert current() == 1

    with service_running():
        round_id = waiting["round_id"]
        assert handler().post(f"/api/rounds/{round_id}/approve").status_code == 202
        finish_work()

    decided = latest_round()
    assert decided["decisions"][0]["decided_by_name"] == "Dana Whitfield"
    assert decided["stage"] == "finished"
    assert decided["version_tried"] == 2
    assert decided["verdict"] == "kept", decided["why"]
    assert decided["why"] == "accuracy improved"
    assert [r["eval_set"] for r in round_runs(round_id)][-3:] == [
        "evaluation",
        "held_out",
        "held_out",
    ]
    assert current() == 2
    assert version_of(2)["approved_by_name"] == "Dana Whitfield"


def test_a_rejection_reaches_the_improver_which_may_propose_again(monkeypatch):
    script = models(monkeypatch, change(), change("Try again, shorter."))
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    improver.record_decision(round_id, "reject", "Too long for the handlers", "HND-01")
    improver.resume(round_id, "reject", "Too long for the handlers")
    assert "Too long for the handlers" in script.last_input()
    again = latest_round()
    assert again["stage"] == "awaiting_change"
    assert again["proposal"]["reason"] == "Try again, shorter."
    assert again["decisions"][0]["decision"] == "rejected"
    assert current() == 1


def test_a_model_not_allowed_goes_back_to_the_improver(monkeypatch):
    script = models(monkeypatch, change(model="someone/huge-model"), done())
    improver.start_round("HND-01")
    assert "isn't one of the models allowed" in script.last_input()
    found = latest_round()
    assert found["decisions"] == []
    assert found["stage"] == "finished"
    assert found["version_tried"] is None


def test_an_approval_while_a_dispatch_runs_is_refused(monkeypatch):
    models(monkeypatch, change())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    with service_running():
        workers = service.app.state.workers
        service.take(workers, "A dispatch")
        try:
            refused = handler().post(f"/api/rounds/{round_id}/approve")
        finally:
            workers.running.release()
    assert refused.status_code == 409
    assert refused.json()["detail"] == "A dispatch is running"
    found = latest_round()
    assert found["decisions"] == []
    assert found["stage"] == "awaiting_change"


def test_a_refused_estimate_rolls_the_version_back(monkeypatch):
    set_settings(spending_limit=0.19)
    script = models(monkeypatch, change(effort="low"), call("run_evaluation"), done())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    improver.record_decision(round_id, "approve", "", "HND-01")
    improver.resume(round_id, "approve", "")
    told = script.last_input()
    assert "could cost about $0.05" in told
    assert "of the round's spending limit is left" in told
    found = latest_round()
    assert found["verdict"] == "rolled_back"
    assert found["why"] == "its evaluations were stopped or refused"
    assert current() == 1


def test_a_round_that_spends_its_limit_starts_no_more_claims(monkeypatch):
    set_settings(spending_limit=0.02, agents_at_once=1)
    models(monkeypatch, done())
    improver.start_round("HND-01")
    found = latest_round()
    first = round_runs(found["round_id"])[0]
    assert first["status"] == "stopped"
    run = api.run(first["run_id"])
    assert 0 < run["summary"]["declined"] < 25
    assert found["stage"] == "finished"
    assert found["cost"] >= 0.02


def test_a_round_stopped_while_waiting_leaves_the_version_and_records_nothing(
    monkeypatch,
):
    models(monkeypatch, change())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    assert handler().post(f"/api/rounds/{round_id}/stop").status_code == 200
    assert latest_round()["stage"] == "stopped"
    assert current() == 1
    with pytest.raises(api.Refused, match="is stopped"):
        improver_api.record_stage(round_id, "improver_working", 0)


def test_a_round_stopped_during_its_evaluations_rolls_the_version_back(monkeypatch):
    stops = iter(range(1000))

    def stopping():
        if next(stops) == 10:
            api.request("POST", f"/rounds/{latest_round()['round_id']}/stop")
        return Answers()

    script = models(monkeypatch, change(), call("run_evaluation"), done())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    improver.record_decision(round_id, "approve", "", "HND-01")
    monkeypatch.setattr(
        connections,
        "chat_model",
        lambda model, effort: script if effort == "medium" else stopping(),
    )
    improver.resume(round_id, "approve", "")
    found = latest_round()
    assert found["stage"] == "stopped"
    assert found["verdict"] is None
    assert current() == 1
    assert version_of(2)["status"] == "rolled_back"
    assert round_runs(round_id)[-1]["status"] == "stopped"


def test_a_round_stopped_after_its_verdict_keeps_it(monkeypatch, graded):
    set_settings(tolerance={"seconds_per_claim": 10.0})

    def stop():
        handler().post(f"/api/rounds/{latest_round()['round_id']}/stop")
        return done()

    models(monkeypatch, change(), call("run_evaluation"), stop)
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    improver.record_decision(round_id, "approve", "", "HND-01")
    improver.resume(round_id, "approve", "")
    found = latest_round()
    assert found["stage"] == "stopped"
    assert found["verdict"] == "kept"
    assert current() == 2


def test_a_round_keeps_the_settings_it_started_with(monkeypatch, graded):
    set_settings(tolerance={"seconds_per_claim": 10.0})

    def raise_the_bar():
        set_settings(objectives={"accuracy": 0.99, "grade": 2.9})
        return change()

    models(monkeypatch, raise_the_bar, call("run_evaluation"), done())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    improver.record_decision(round_id, "approve", "", "HND-01")
    improver.resume(round_id, "approve", "")
    found = latest_round()
    assert found["settings"]["objectives"] == {"accuracy": 0.6, "grade": 1.0}
    assert found["verdict"] == "kept"


def test_the_next_round_follows_an_approved_recipe(monkeypatch):
    script = models(
        monkeypatch,
        change(effort="low"),
        call("run_evaluation"),
        recipe_change(),
        done(),
        done("Round two."),
    )
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    for _ in range(2):
        improver.record_decision(round_id, "approve", "", "HND-01")
        improver.resume(round_id, "approve", "")
    assert latest_round()["stage"] == "finished"
    recipes = handler().get("/api/recipes").json()
    assert recipes[0]["version"] == 2
    assert recipes[0]["approved_by_name"] == "Dana Whitfield"

    improver.start_round("HND-01")
    assert latest_round()["recipe_version"] == 2
    assert "## Recipe 2" in str(script.seen[-1][0].content)


def test_the_improvers_model_calls_count_against_its_round(monkeypatch):
    monkeypatch.setattr(improver, "MAX_MODEL_CALLS", 2)
    models(monkeypatch, *[call("read_results", n=str(n)) for n in range(5)])
    improver.start_round("HND-01")
    found = latest_round()
    assert found["stage"] == "finished"
    with engine().connect() as conn:
        calls = conn.execute(
            select(model_calls).where(model_calls.c.round_id == found["round_id"])
        ).all()
        everything = conn.scalar(select(func.sum(model_calls.c.cost)))
    assert len(calls) == 2
    assert found["cost"] == pytest.approx(everything)
    spending = improver_api.spending(found["round_id"])
    assert spending["spent"] == pytest.approx(found["cost"])


def test_a_version_scores_only_whole_finished_round_evaluations(monkeypatch):
    models(monkeypatch, done())
    improver.start_round("HND-01")
    with engine().connect() as conn:
        before = version_scores(conn, 1)
    settings = {"model": "openai/gpt-6-luna", "reasoning_effort": "low"}
    for tiny in (False, True):
        run = api.create_evaluation(
            {**settings, "concurrency": 5, "eval_set": "held_out", "tiny": tiny}
        )
        dispatcher.dispatch(run, set())
    round_id = improver_api.create_round("HND-01")["round_id"]
    run = improver_api.create_evaluation(
        round_id, {"eval_set": "held_out", "version": 1, **settings}
    )
    handler().post(f"/api/rounds/{round_id}/stop")
    assert dispatcher.dispatch(run, set())["status"] == "stopped"
    with engine().connect() as conn:
        after = version_scores(conn, 1)
    assert after == before
    assert after["held_out"]["runs"] == 2
    assert after["evaluation"]["runs"] == 1


def test_a_restart_leaves_a_waiting_round_waiting_and_resumes_it(monkeypatch):
    models(monkeypatch, change(effort="low"), call("run_evaluation"), done())
    improver.start_round("HND-01")
    round_id = latest_round()["round_id"]
    with service_running():
        assert latest_round()["stage"] == "awaiting_change"
        assert handler().post(f"/api/rounds/{round_id}/approve").status_code == 202
        finish_work()
    found = latest_round()
    assert found["stage"] == "finished"
    assert found["verdict"] is not None


def test_a_restart_stops_a_round_left_evaluating():
    created = improver_api.create_round("HND-01")
    improver_api.record_stage(created["round_id"], "evaluating", 2)
    with service_running():
        pass
    assert latest_round()["stage"] == "stopped"


def test_handlers_who_cant_approve_cant_run_rounds():
    round_id = improver_api.create_round("HND-01")["round_id"]
    marcus = handler(MARCUS)
    nobody = TestClient(app)
    for path in ("start", f"{round_id}/stop", f"{round_id}/approve"):
        assert marcus.post(f"/api/rounds/{path}").status_code == 403, path
        assert nobody.post(f"/api/rounds/{path}").status_code == 401, path
    reject = f"/api/rounds/{round_id}/reject"
    assert marcus.post(reject, json={"reason": "No"}).status_code == 403
    assert nobody.post(reject, json={"reason": "No"}).status_code == 401


def test_a_round_is_one_langfuse_session_and_its_claims_are_tagged(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_HOST", "http://127.0.0.1:9")
    config = improver.round_config({"round_id": 7, "thread_id": "round-7-abc"})
    assert config.get("metadata", {})["langfuse_session_id"] == "improvement-round-7"
    assert config.get("configurable", {})["thread_id"] == "round-7-abc"
    assignment = harness.Assignment(12, 7, False, api.current_version())
    claim = harness.thread_config("E12-CLM-1001-x", tuple(assignment.tags()))
    assert claim.get("metadata", {})["langfuse_tags"] == ["run-12", "round-7"]
