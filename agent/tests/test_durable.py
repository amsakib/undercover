"""The claim agent's durable state: waiting for a sign-off, and carrying on
after a restart. A restart is a new graph on the same checkpointer."""

import itertools

import pytest
from langchain_core.messages import AIMessage

from agent import api, harness
from agent.tests.stubs import StubModel, call, claim, decision, declines, steps, stub


def tool_calls(claim_id):
    return [s["text"].split()[0] for s in steps(claim_id) if s["kind"] == "tool_call"]


def stopped_after_two_steps(claim_id):
    """Work a claim and stop it, like Ctrl-C, after its first two tool calls."""
    with pytest.raises(KeyboardInterrupt):
        harness.work_claim(
            claim_id,
            stub(
                call("get_claim"),
                call("get_policy", {"policy_id": "POL-2001"}, "2"),
                KeyboardInterrupt(),
            ),
        )


def test_a_sign_off_resumes_the_claim_and_pays_it_once():
    harness.work_claim("CLM-1001", stub(decision("approve", 1250)))
    api.request("POST", "/claims/CLM-1001/sign-off", json={"handler_id": "HND-02"})
    assert claim("CLM-1001")["status"] == "in_progress"

    line = harness.resume_claim("CLM-1001", stub())
    assert line == "CLM-1001 approve $1,250.00 decided"
    result = claim("CLM-1001")
    assert result["payment"]["amount"] == 1250
    assert result["payment"]["signed_off_by"] == "HND-02"
    assert result["payment"]["signed_off_at"] == result["decision"]["signed_off_at"]

    again = harness.resume_claim("CLM-1001", stub())
    assert again == "CLM-1001 is decided, so there is nothing to carry on with"
    paid = [s for s in steps("CLM-1001") if s["text"] == "Paid the approved payout."]
    assert len(paid) == 1


def test_a_claim_waiting_for_sign_off_is_left_alone():
    harness.work_claim("CLM-1001", stub(decision("approve", 1250)))
    line = harness.resume_claim("CLM-1001", stub())
    assert line == "CLM-1001 is awaiting_signoff, so there is nothing to carry on with"
    assert claim("CLM-1001")["payment"] is None


def test_a_stopped_claim_carries_on_from_its_last_step():
    stopped_after_two_steps("CLM-1001")
    stopped = claim("CLM-1001")
    assert stopped["status"] == "in_progress"
    assert stopped["attempts"] == 0

    line = harness.resume_claim("CLM-1001", stub(decision("approve", 420, "3")))
    assert line == "CLM-1001 approve $420.00 decided"
    result = claim("CLM-1001")
    assert result["thread_id"] == stopped["thread_id"]
    assert result["attempts"] == 0
    assert result["payment"]["amount"] == 420
    assert tool_calls("CLM-1001") == ["get_claim", "get_policy", "record_decision"]


def test_a_stop_after_the_decision_is_recorded_leaves_one_decision(monkeypatch):
    record = api.record_decision

    def record_then_stop(claim_id, body):
        record(claim_id, body)
        raise KeyboardInterrupt

    monkeypatch.setattr(api, "record_decision", record_then_stop)
    with pytest.raises(KeyboardInterrupt):
        harness.work_claim("CLM-1001", stub(decision("approve", 420)))
    decided_at = claim("CLM-1001")["decision"]["decided_at"]
    monkeypatch.setattr(api, "record_decision", record)

    harness.resume_claim("CLM-1001", stub())
    result = claim("CLM-1001")
    assert result["status"] == "decided"
    assert result["decision"]["decided_at"] == decided_at
    assert result["payment"]["amount"] == 420


def test_a_claim_that_fails_with_an_error_starts_afresh():
    failing = StubModel(replies=(RuntimeError("boom") for _ in itertools.count()))
    harness.work_claim("CLM-1001", failing)
    first = claim("CLM-1001")
    assert first["status"] == "waiting"
    assert first["attempts"] == 1
    config = harness.thread_config(first["thread_id"])
    assert harness.checkpointer().get_tuple(config) is None

    harness.work_claim("CLM-1001", declines())
    second = claim("CLM-1001")
    assert second["thread_id"] != first["thread_id"]
    assert second["status"] == "decided"
    assert second["attempts"] == 1


def test_a_claim_with_no_saved_step_starts_its_thread():
    api.start_claim("CLM-1005", "CLM-1005-t")
    line = harness.resume_claim("CLM-1005", declines())
    assert line == "CLM-1005 decline $0.00 decided"
    assert claim("CLM-1005")["attempts"] == 0


def test_a_new_run_carries_on_and_finishes_a_stopped_run():
    stopped_run = api.start_run(2)
    api.save_todos(
        stopped_run["run_id"],
        [{"text": "Work CLM-1001", "status": "in_progress", "claim_id": "CLM-1001"}],
    )
    stopped_after_two_steps("CLM-1001")

    def claim_llm(claim_id):
        return stub(decision("decline", 0, "3")) if claim_id == "CLM-1001" else None

    run = harness.run_queue(
        1,
        stub(
            call("work_claim", {"claim_id": "CLM-1002"}, "w"),
            call("finish_run", {"summary": "One claim."}, "f"),
            AIMessage(content="Done."),
        ),
        lambda claim_id: claim_llm(claim_id) or declines(),
    )
    finished = api.run(stopped_run["run_id"])
    assert finished["status"] == "finished"
    assert finished["summary"].startswith(
        f"Stopped before it finished; finished by run {run['run_id']}."
    )
    assert "CLM-1001 decline $0.00 decided" in finished["summary"]
    assert run["status"] == "finished"
    assert run["summary"] == "One claim."
    assert claim("CLM-1001")["attempts"] == 0
    assert claim("CLM-1002")["status"] == "decided"


def test_signed_off_claims_are_the_ones_the_service_picks_up():
    harness.work_claim("CLM-1001", stub(decision("approve", 1250)))
    stopped_after_two_steps("CLM-1002")
    api.request("POST", "/claims/CLM-1001/sign-off", json={"handler_id": "HND-02"})
    assert [c["claim_id"] for c in harness.in_progress()] == ["CLM-1001", "CLM-1002"]
    assert [c["claim_id"] for c in harness.signed_off()] == ["CLM-1001"]
