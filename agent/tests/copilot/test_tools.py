"""The Copilot's tools: each shows what the dashboard does, and acts as the handler."""

import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent.copilot.tools import COPILOT_TOOLS
from agent.tests.copilot.playing import asked, held, scripted, tool_answers
from agent.tests.stubs import call
from backend.db import engine
from backend.main import app
from backend.tables import answer_key
from backend.tests import records
from backend.tests.tokens import AGENT_KEY, agent_headers, headers

DONE = AIMessage(content="Done.")


def used(handler, monkeypatch, tool, **arguments):
    """Have the model use one tool, and return its card and what the model saw."""
    seen = []

    def reads(messages):
        seen.extend(tool_answers(messages))
        return DONE

    scripted(monkeypatch, call(tool, arguments), reads)
    _, turn = asked(handler)
    (card,) = turn["steps"]
    return card, seen[-1]


def found(handler, monkeypatch, tool, **arguments):
    """What a tool gave the model, read as JSON."""
    card, text = used(handler, monkeypatch, tool, **arguments)
    assert card["status"] == "done", text
    return json.loads(text)


def shown(handler, path):
    """What the dashboard is shown at a path."""
    return handler.get(f"/api{path}").json()


def without(record, *names):
    return {k: v for k, v in record.items() if k not in names}


@pytest.fixture
def agents():
    return TestClient(app, headers=headers() | agent_headers())


def test_the_queue_with_what_needs_a_handler(dana, agents, monkeypatch):
    held("CLM-1008")
    records.decide(agents, "CLM-1002", "refer", 0)
    records.decide(agents, "CLM-1003", payout=1250.0)
    agents.post("/api/claims/CLM-1003/send-back", json={"note": "Look again."})
    agents.post("/api/claims/CLM-1004/start", json={"thread_id": "t"})
    agents.post("/api/claims/CLM-1004/stop")
    queue = found(dana, monkeypatch, "get_queue")
    claims = shown(dana, "/claims")
    assert queue["claims"] == [without(c, "thread_id") for c in claims]
    needs = queue["needs_a_handler"]
    (waiting,) = needs["held_for_sign_off"]
    assert (waiting["claim_id"], waiting["payout"]) == ("CLM-1008", 2240.0)
    assert [c["claim_id"] for c in needs["referred"]] == ["CLM-1002"]
    sent_back = needs["sent_back_not_worked_yet"]
    assert [c["claim_id"] for c in sent_back] == ["CLM-1003"]
    assert [c["claim_id"] for c in needs["stopped_until_resumed"]] == ["CLM-1004"]
    assert needs["left_for_a_handler"] == []


@pytest.mark.parametrize(
    ("tool", "arguments", "path"),
    [
        ("find_customers", {"name": "patel"}, "/customers?name=patel"),
        ("get_customer", {"customer_id": "CUS-3001"}, "/customers/CUS-3001"),
        ("get_policy", {"policy_id": "POL-2001"}, "/policies/POL-2001"),
    ],
)
def test_a_lookup_gives_what_the_app_does(dana, monkeypatch, tool, arguments, path):
    assert found(dana, monkeypatch, tool, **arguments) == shown(dana, path)


def test_a_claim_and_the_settings(dana, monkeypatch):
    held("CLM-1008")
    claim = found(dana, monkeypatch, "get_claim", claim_id="CLM-1008")
    assert claim == without(shown(dana, "/claims/CLM-1008"), "thread_id")
    settings = found(dana, monkeypatch, "get_settings")
    assert settings == shown(dana, "/settings")["settings"]


def test_a_claims_steps(dana, agents, monkeypatch):
    agents.post("/api/claims/CLM-1001/start", json={"thread_id": "t"})
    step = {"kind": "message", "text": "x" * 900, "detail": None}
    agents.post("/api/claims/CLM-1001/steps", json=step)
    (found_step,) = found(dana, monkeypatch, "get_claim_steps", claim_id="CLM-1001")
    assert (found_step["kind"], found_step["text"]) == ("message", "x" * 400)


def test_the_latest_dispatch(dana, monkeypatch):
    assert used(dana, monkeypatch, "get_latest_dispatch")[1] == (
        "There hasn't been a dispatch yet."
    )
    run = records.new_dispatch(3)
    latest = found(dana, monkeypatch, "get_latest_dispatch")
    assert (latest["run_id"], latest["concurrency"]) == (run["run_id"], 3)
    assert len(latest["claims"]) == len(run["claims"])
    assert latest["summary"] == shown(dana, "/dispatches/latest")["summary"]


def test_the_evaluations_without_our_handlers_decisions(dana, agents, monkeypatch):
    run = records.new_evaluation()
    for copy in run["claims"]:
        records.decide(agents, copy["claim_id"], "decline", 0)
    (evaluation,) = found(dana, monkeypatch, "list_evaluations")
    assert evaluation["measures"] == shown(dana, "/evaluations")[0]["measures"]
    with engine().connect() as conn:
        reasons = set(conn.scalars(select(answer_key.c.reason)))
    texts = [json.dumps(evaluation)]
    copy_id = run["claims"][0]["claim_id"]
    for tool in ("get_claim", "get_claim_steps"):
        texts.append(used(dana, monkeypatch, tool, claim_id=copy_id)[1])
    texts.append(used(dana, monkeypatch, "get_queue")[1])
    for text in texts:
        assert not any(reason in text for reason in reasons)
        assert "handler_decision" not in text


@pytest.mark.parametrize(
    ("arguments", "used_numbers"),
    [
        ({}, (25, 5)),
        ({"claim_agents": 4}, (4, 5)),
        ({"max_claims": 2}, (25, 2)),
        ({"max_claims": 99}, (25, 26)),
    ],
)
def test_a_dispatch_uses_the_numbers_in_settings_unless_told(
    dana, monkeypatch, claim_agent, arguments, used_numbers
):
    card, text = used(dana, monkeypatch, "start_dispatch", **arguments)
    run = shown(dana, "/dispatches/latest")
    claim_agents, claims = used_numbers
    assert (run["concurrency"], len(run["claims"])) == used_numbers
    assert json.loads(text) == {
        "run_id": run["run_id"],
        "claim_agents": claim_agents,
        "claims": claims,
    }
    assert card["kind"] == "action"
    assert claim_agent == [{"operation": "work_run", "run_id": run["run_id"]}]


@pytest.mark.parametrize(("asked_for", "used_number"), [(None, 25), (5, 5)])
def test_an_evaluation_is_started_as_asked(
    dana, monkeypatch, claim_agent, asked_for, used_number
):
    arguments = {"claim_agents": asked_for} if asked_for else {}
    card, _ = used(
        dana,
        monkeypatch,
        "start_evaluation",
        eval_set="held_out",
        tiny=True,
        **arguments,
    )
    (run,) = shown(dana, "/evaluations")
    assert (run["eval_set"], run["tiny"]) == ("held_out", True)
    assert run["concurrency"] == used_number
    assert card["input"].startswith("held_out tiny")
    assert len(claim_agent) == 1


def test_a_decision_is_sent_back_under_the_handlers_name(dana, monkeypatch):
    held("CLM-1008")
    card, _ = used(
        dana,
        monkeypatch,
        "send_back_claim",
        claim_id="CLM-1008",
        note="Check the credit.",
    )
    claim = shown(dana, "/claims/CLM-1008")
    assert claim["status"] == "sent_back"
    (sent_back,) = claim["sent_back"]
    assert sent_back["note"] == "Check the credit."
    assert "Dana Whitfield" in sent_back.values()
    assert card["input"] == "CLM-1008"
    assert card["arguments"]["note"] == "Check the credit."


def test_a_dispatchs_card_says_the_numbers_asked_for(dana, monkeypatch):
    arguments = {"claim_agents": 4, "max_claims": 2}
    card, _ = used(dana, monkeypatch, "start_dispatch", **arguments)
    assert card["input"] == "4 claim agents 2 claims at most"


def test_a_refusal_is_a_refused_card_and_reaches_the_model(
    dana, monkeypatch, claim_agent
):
    used(dana, monkeypatch, "start_dispatch")
    card, text = used(dana, monkeypatch, "start_dispatch")
    assert card["status"] == "refused"
    assert card["result"] == text
    assert "Refused (" not in text
    assert "dispatch" in text.lower()
    assert len(claim_agent) == 1


def test_a_wrong_call_is_a_failed_card(dana, monkeypatch):
    card, text = used(dana, monkeypatch, "get_claim")
    assert card["status"] == "failed"
    assert "claim_id" in text


def test_a_tool_there_isnt_is_told_to_the_model(dana, monkeypatch):
    seen = []
    scripted(
        monkeypatch,
        call("pay_claim", {"claim_id": "CLM-1001"}),
        lambda messages: seen.extend(tool_answers(messages)) or DONE,
    )
    _, turn = asked(dana)
    assert (turn["status"], turn["steps"]) == ("done", [])
    assert "pay_claim is not a valid tool" in seen[0]


def test_the_model_sees_no_sign_in_or_context_among_the_inputs():
    for tool in COPILOT_TOOLS:
        assert "runtime" not in tool.tool_call_schema.model_json_schema()["properties"]


CONTEXT_CALLS = {
    "lookup_term": {"term": "unattended"},
    "read_section": {"document": "claims_manual", "number": 1},
}


def test_the_copilot_calls_only_the_context_layer_on_the_gateway(
    dana, monkeypatch, gateway
):
    held("CLM-1008")
    calls = [call(name, args, name) for name, args in CONTEXT_CALLS.items()]
    others = [call("get_queue"), call("get_claim", {"claim_id": "CLM-1008"}, "c")]
    scripted(monkeypatch, *calls, *others, DONE)
    _, turn = asked(dana)
    assert [s["tool"] for s in turn["steps"]] == [
        "lookup_term",
        "read_section",
        "get_queue",
        "get_claim",
    ]
    assert {s["status"] for s in turn["steps"]} == {"done"}
    assert gateway.names() == [f"undercover-context___{n}" for n in CONTEXT_CALLS]
    files = turn["steps"][0]["detail"]["files"]
    assert files
    assert turn["steps"][0]["kind"] == "context"


def test_no_request_carries_the_agents_key(dana, monkeypatch, context_layer):
    sent = []
    request = TestClient.request

    def watched(self, method, url, **kwargs):
        sent.append((str(url), str(kwargs) + str(dict(self.headers))))
        return request(self, method, url, **kwargs)

    held("CLM-1008")
    monkeypatch.setattr(TestClient, "request", watched)
    scripted(
        monkeypatch,
        call("get_claim", {"claim_id": "CLM-1008"}, "1"),
        call("start_dispatch", {}, "2"),
        call("lookup_term", {"term": "unattended"}, "3"),
        call("sign_off_claim", {"claim_id": "CLM-1008"}, "4"),
    )
    asked(dana)
    assert any(url.endswith("/turns/1/pause") for url, _ in sent)
    for url, details in sent:
        assert AGENT_KEY not in details, url
        assert "X-API-Key" not in details, url
