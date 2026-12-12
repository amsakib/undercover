"""A claim sent back with a note: the agent decides it again, once, from where it
paused or afresh, with the note in front of the model."""

import itertools
import threading
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import update

from agent import api, check, dispatcher, graph, harness, heartbeat, tools
from agent.tests.stubs import (
    StubModel,
    approval,
    call,
    claim,
    context,
    decision,
    declines,
    new_dispatch,
    on_model,
    resume,
    send_back,
    sign_off,
    steps,
    stub,
    work,
)
from agent.tests.test_tools import invoke
from backend.db import engine
from backend.seed import INSTRUCTIONS
from backend.tables import claims

NOTE = "The hotel receipt covers two nights, but the delay was one."


def held(claim_id="CLM-1001", payout=1250):
    work(claim_id, stub(*approval(payout)))


def held_and_sent_back(claim_id="CLM-1001"):
    held(claim_id)
    send_back(claim_id, NOTE)


def seen_by(model_replies):
    """A model that records the messages of its first call, then replies."""
    seen = []

    def first(messages):
        seen.extend(messages)
        return model_replies[0]

    return StubModel(replies=iter([first, *model_replies[1:]])), seen


def went_quiet(claim_id):
    at = datetime.now(UTC) - timedelta(minutes=6)
    with engine().begin() as conn:
        conn.execute(
            update(claims)
            .where(claims.c.claim_id == claim_id)
            .values(resume_heard_at=at.isoformat())
        )


def dies(*replies):
    """A model whose process stops after these replies."""
    return stub(*replies, KeyboardInterrupt())


def test_the_model_sees_the_note_and_decides_again():
    held_and_sent_back()
    model, seen = seen_by([decision("decline", 0, "9")])
    assert resume("CLM-1001", model) == "CLM-1001 decline $0.00 decided"
    note = seen[-1]
    assert isinstance(note, HumanMessage)
    assert note.text.startswith(
        "Dana Whitfield, a senior handler, reviewed the decision recorded on "
        "CLM-1001 (approve, a payout of $1,250.00"
    )
    assert NOTE in note.text
    assert "against the policy wording and the claims manual" in note.text
    assert "refer the claim to a handler" in note.text
    decided = claim("CLM-1001")
    assert decided["decision"]["decision"] == "decline"
    assert decided["payment"] is None
    assert [s["note"] for s in decided["sent_back"]] == [NOTE]


def test_a_new_decision_within_the_limit_is_paid():
    held_and_sent_back()
    assert resume("CLM-1001", stub(*approval(420, "9"))).endswith("$420.00 decided")
    assert claim("CLM-1001")["payment"]["amount"] == 420


def test_a_new_decision_over_the_limit_waits_again_and_can_be_sent_back_again():
    held_and_sent_back()
    line = resume("CLM-1001", stub(*approval(1100, "8")))
    assert line == "CLM-1001 approve $1,100.00 waiting for sign-off"
    send_back("CLM-1001", "Closer. Look at the taxis.")
    model, seen = seen_by([decision("decline", 0, "9")])
    resume("CLM-1001", model)
    notes = [m.text for m in seen if "reviewed the decision" in m.text]
    assert len(notes) == 2
    assert "Closer. Look at the taxis." in notes[1]
    assert "$1,100.00" in notes[1]
    assert claim("CLM-1001")["status"] == "decided"


def test_a_decision_after_a_send_back_can_be_signed_off():
    held_and_sent_back()
    resume("CLM-1001", stub(*approval(1100, "8")))
    sign_off("CLM-1001")
    assert resume("CLM-1001") == "CLM-1001 approve $1,100.00 decided"
    assert claim("CLM-1001")["payment"]["amount"] == 1100


def test_the_old_decision_is_never_paid(monkeypatch):
    held_and_sent_back()
    paid = []
    monkeypatch.setattr(tools, "pay", lambda *args: paid.append(args))
    assert "back in the queue" in resume("CLM-1001", stub(AIMessage("I agree.")))
    assert paid == []
    assert claim("CLM-1001")["payment"] is None


def test_the_model_has_its_full_allowance_again(monkeypatch):
    monkeypatch.setattr(graph, "MAX_MODEL_CALLS", 3)
    held_and_sent_back()
    lookups = [call("get_claim", n="5"), call("get_claim", n="6")]
    line = resume("CLM-1001", stub(*lookups, decision("decline", 0, "7")))
    assert line == "CLM-1001 decline $0.00 decided"


def test_a_resume_after_a_dispatch_took_the_claim_is_refused():
    held_and_sent_back()
    api.take_sent_back_claim("CLM-1001", "dispatch")
    with pytest.raises(harness.CannotResume, match="CLM-1001 is in_progress"):
        resume("CLM-1001")


def test_a_claim_taken_between_the_check_and_the_take_is_refused(monkeypatch):
    held_and_sent_back()

    def beaten(claim_id, taken_by):
        raise api.Refused("Refused (409): Claim CLM-1001 is in_progress")

    monkeypatch.setattr(api, "take_sent_back_claim", beaten)
    with pytest.raises(harness.CannotResume, match="is in_progress"):
        resume("CLM-1001")
    assert work("CLM-1001", stub()).startswith("CLM-1001 is left alone")


def test_a_dispatch_works_a_send_back_the_agent_never_received(monkeypatch):
    held_and_sent_back()
    model, seen = seen_by([decision("decline", 0, "9")])
    on_model(monkeypatch, lambda: model)
    finished = dispatcher.dispatch(new_dispatch(["CLM-1001"]))
    assert finished["summary"]["declined"] == 1
    assert NOTE in seen[-1].text
    assert claim("CLM-1001")["attempts"] == 0


def test_a_dispatch_that_listed_a_claim_before_its_resume_leaves_it_alone(monkeypatch):
    held_and_sent_back()
    run = new_dispatch(["CLM-1001"])
    api.take_sent_back_claim("CLM-1001", "resume")
    on_model(monkeypatch, stub)
    finished = dispatcher.dispatch(run)
    assert claim("CLM-1001")["status"] == "in_progress"
    assert finished["summary"]["in_progress"] == ["CLM-1001"]


def test_a_dispatch_carries_on_a_resume_that_died_before_it_began():
    held_and_sent_back()
    api.take_sent_back_claim("CLM-1001", "resume")
    assert work("CLM-1001", stub()) == (
        "CLM-1001 is being resumed, so it is left alone"
    )
    went_quiet("CLM-1001")
    model, seen = seen_by([decision("decline", 0, "9")])
    assert work("CLM-1001", model) == "CLM-1001 decline $0.00 decided"
    assert NOTE in seen[-1].text


def test_a_dispatch_carries_on_a_resume_that_died_partway_with_one_note():
    held_and_sent_back()
    with pytest.raises(KeyboardInterrupt):
        resume("CLM-1001", dies(call("get_claim", n="8")))
    went_quiet("CLM-1001")
    model, seen = seen_by([decision("decline", 0, "9")])
    work("CLM-1001", model)
    assert len([m for m in seen if NOTE in m.text]) == 1
    assert claim("CLM-1001")["decision"]["decision"] == "decline"


def test_a_claim_stopped_just_before_its_pause_reaches_it_then_reads_the_note(
    monkeypatch,
):
    def stops(value):
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(graph, "interrupt", stops)
        with pytest.raises(KeyboardInterrupt):
            held()
    assert claim("CLM-1001")["status"] == "awaiting_signoff"
    send_back("CLM-1001", NOTE)
    with pytest.raises(harness.CannotResume, match="isn't paused"):
        resume("CLM-1001")
    model, seen = seen_by([decision("decline", 0, "9")])
    assert work("CLM-1001", model) == "CLM-1001 decline $0.00 decided"
    assert "record_decision" in [m.name for m in seen if isinstance(m, ToolMessage)]
    assert NOTE in seen[-1].text


def test_a_claim_stopped_before_its_place_was_saved_starts_afresh_with_the_note(
    monkeypatch,
):
    record = api.record_decision

    def record_then_stop(claim_id, body):
        record(claim_id, body)
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(api, "record_decision", record_then_stop)
        with pytest.raises(KeyboardInterrupt):
            held()
    send_back("CLM-1001", NOTE)
    with pytest.raises(harness.CannotResume, match="isn't paused"):
        resume("CLM-1001")
    model, seen = seen_by([decision("decline", 0, "9")])
    assert work("CLM-1001", model) == "CLM-1001 decline $0.00 decided"
    assert [m.text for m in seen[1:]][0] == "Please decide CLM-1001."
    assert NOTE in seen[-1].text


def test_a_sent_back_claim_that_fails_starts_afresh_with_the_note():
    held_and_sent_back()
    failing = StubModel(replies=(RuntimeError("boom") for _ in itertools.count()))
    assert "back in the queue" in resume("CLM-1001", failing)
    assert claim("CLM-1001")["status"] == "waiting"
    model, seen = seen_by([decision("decline", 0, "9")])
    work("CLM-1001", model)
    assert [m.text for m in seen][1] == "Please decide CLM-1001."
    assert NOTE in seen[2].text
    assert claim("CLM-1001")["status"] == "decided"


@pytest.mark.parametrize("route", ["direct", "gateway"])
def test_the_note_is_in_neither_the_claim_the_model_reads_nor_the_check(
    route, request, monkeypatch
):
    held_and_sent_back()
    if route == "gateway":
        request.getfixturevalue("gateway")
    read = invoke(tools.get_claim, context("CLM-1001", route))
    assert NOTE not in read
    assert "sent_back_by" not in read
    assert "being_resumed" not in read
    screened = []
    real = check.screen

    def screen(text, record):
        screened.append(text)
        return real(text, record)

    monkeypatch.setattr(check, "screen", screen)
    api.take_sent_back_claim("CLM-1001", "dispatch")
    api.release("CLM-1001", "It failed.")
    work("CLM-1001", declines())
    assert NOTE not in screened[0]


def test_a_resume_that_hits_a_rate_limit_stays_in_progress():
    held_and_sent_back()
    limited = StubModel(replies=iter([ModelRateLimitError("429")] * 10))
    with pytest.raises(ModelRateLimitError):
        resume("CLM-1001", limited)
    assert claim("CLM-1001")["status"] == "in_progress"


def test_a_resume_tells_the_app_it_is_going_until_it_ends(monkeypatch):
    held_and_sent_back()
    monkeypatch.setattr(heartbeat, "INTERVAL_SECONDS", 0.01)
    told = []
    twice = threading.Event()

    def telling(claim_id):
        told.append(claim_id)
        if len(told) == 1:
            raise api.Refused("The app is busy")
        twice.set()

    monkeypatch.setattr(api, "record_claim_heartbeat", telling)

    def waits(messages):
        assert twice.wait(5)
        return decision("decline", 0, "9")

    resume("CLM-1001", stub(waits))
    assert set(told) == {"CLM-1001"}
    assert claim("CLM-1001")["status"] == "decided"


def test_the_notes_words_are_in_code_not_in_the_instructions():
    instructions = (INSTRUCTIONS / "claim.md").read_text()
    assert "senior handler's review of the decision" not in instructions
    assert "sends it back with a note" in instructions


def test_the_steps_show_the_note_and_that_the_agent_decides_again():
    held_and_sent_back()
    resume("CLM-1001", declines())
    found = [(s["kind"], s["text"]) for s in steps("CLM-1001")]
    at = found.index(("sent_back", NOTE))
    assert found[at + 1] == (
        "message",
        "Deciding the claim again with the handler's note.",
    )
