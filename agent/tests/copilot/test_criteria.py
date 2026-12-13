"""The success criteria we agreed: the table, and the evaluation it's made from."""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent.copilot import api, criteria, waiting
from agent.tests.copilot.playing import (
    Clock,
    asked,
    finish,
    scripted,
    stop,
    tool_answers,
)
from agent.tests.stubs import call
from backend import agent_transport
from backend.main import app
from backend.tests import records
from backend.tests.tokens import agent_headers, headers

NONE_PAID = "None paid over the limit yet, so there is none to approve"
OVER = "| Over the limit | Every payout over $1,000.00 approved by a person |"


def targets(paid=0, signed_off=0):
    return {
        "straight_through_target": 0.7,
        "accuracy_target": 0.6,
        "approval_limit": 1000.0,
        "over_the_limit": {"paid": paid, "signed_off": signed_off},
    }


def measures(straight_through, accuracy):
    return {"straight_through": straight_through, "accuracy": accuracy}


def test_a_criterion_exactly_on_its_target_is_met():
    text = criteria.report(targets(2, 2), measures(0.7, 15 / 25), "From evaluation 3.")
    assert text.splitlines() == [
        "| Criterion | Target | Figure | Met |",
        "|---|---|---|---|",
        "| Straight through | At least 70% | 70% | Yes |",
        "| Accuracy | At least 60% | 60% | Yes |",
        f"{OVER} 2 of 2 signed off | Yes |",
        "",
        "All three are met.",
        "",
        "From evaluation 3.",
    ]


def test_a_missed_criterion_is_named():
    text = criteria.report(targets(2, 1), measures(0.68, 0.6), "")
    assert "| Straight through | At least 70% | 68% | No |" in text
    assert "1 of 2 signed off | No |" in text
    assert "Not all three are met. Missed: Straight through, Over the limit." in text


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def agents():
    return TestClient(app, headers=headers() | agent_headers())


def checked(handler, monkeypatch):
    """Ask the question, and return the tool's answer."""
    seen = []

    def reads(messages):
        seen.extend(tool_answers(messages))
        return AIMessage(content="Here it is.")

    scripted(monkeypatch, call("check_success_criteria"), reads)
    _, turn = asked(handler, "Are we meeting the success criteria we agreed?")
    assert turn["steps"][0]["status"] == "done", turn
    return seen[0]


def without_figures(text, reason):
    """The first two rows have no figure, the third is there, and the reason is
    given."""
    lines = text.splitlines()
    assert lines[2] == "| Straight through | At least 70% | No figure | Not known |"
    assert lines[3] == "| Accuracy | At least 60% | No figure | Not known |"
    assert lines[4] == f"{OVER} {NONE_PAID} | Yes |"
    assert lines[6].startswith("We can't say whether all three are met")
    assert reason in lines[8]


def test_the_figures_come_from_the_evaluation_settings_and_the_apps_count(
    dana, monkeypatch, clock, agents, claim_agent
):
    records.decide(agents, "CLM-1008", payout=2240.0)
    dana.post("/api/claims/CLM-1008/sign-off")

    def worked():
        (run_id,) = [p["run_id"] for p in claim_agent]
        copies = agents.get(f"/api/runs/{run_id}").json()["claims"]
        for n, copy in enumerate(copies):
            answer = ("decline", 0) if n < 20 else ("refer", 0)
            records.decide(agents, copy["claim_id"], *answer)
        finish(agents, run_id)

    clock.then = {2: worked}
    text = checked(dana, monkeypatch)
    (run,) = dana.get("/api/evaluations").json()
    assert (run["eval_set"], run["tiny"]) == ("held_out", False)
    assert run["concurrency"] == 25
    accuracy = run["measures"]["accuracy"]
    met = "Yes" if accuracy >= 0.6 else "No"
    lines = text.splitlines()
    assert lines[2] == "| Straight through | At least 70% | 80% | Yes |"
    assert lines[3] == f"| Accuracy | At least 60% | {accuracy:.0%} | {met} |"
    assert lines[4] == f"{OVER} 1 of 1 signed off | Yes |"
    assert lines[8].startswith(f"From evaluation {run['run_id']} of the whole")


def test_an_evaluation_that_stops_partway_gives_no_figures(
    dana, monkeypatch, clock, claim_agent
):
    clock.then = {3: lambda: stop(claim_agent[0]["run_id"], "The model failed")}
    without_figures(checked(dana, monkeypatch), "stopped early: The model failed")


def test_an_evaluation_still_going_gives_no_figures(dana, monkeypatch, clock):
    without_figures(checked(dana, monkeypatch), "is still going")
    assert sum(clock.sleeps) == waiting.LONGEST_WAIT


def test_an_evaluation_the_app_refuses_gives_no_figures(dana, monkeypatch, clock):
    records.new_dispatch()
    without_figures(checked(dana, monkeypatch), "wasn't started: A dispatch is running")


def test_the_agent_not_running_gives_no_figures(dana, monkeypatch, clock):
    def down(payload):
        raise agent_transport.Unreachable("refused")

    monkeypatch.setattr(agent_transport, "send", down)
    without_figures(checked(dana, monkeypatch), "wasn't started: The agent's service")


def test_no_tool_reads_the_scoreboards_claims():
    """An evaluation's page has our handlers' decisions, so the Copilot has no way to
    it."""
    assert not hasattr(api, "evaluation")
