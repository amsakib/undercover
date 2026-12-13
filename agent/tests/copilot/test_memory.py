"""What the Copilot remembers of each handler, on a stand-in store."""

import logging

import pytest
from langchain_core.exceptions import ModelError
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from agent import connections
from agent.copilot.memory import COPILOT_MEMORY
from agent.tests.copilot.playing import answered, asked, held, scripted
from agent.tests.stubs import StandInStore, call

ANSWER = AIMessage(content="CLM-1008 needs you.")


@pytest.fixture
def store(monkeypatch):
    found = StandInStore()
    stores = {COPILOT_MEMORY: found}
    monkeypatch.setattr(connections, "memory_store", stores.__getitem__)
    return found


def test_a_turn_first_looks_up_what_bears_on_the_message(dana, monkeypatch, store):
    store.memories = [("Likes short tables.", "/handlers/HND-01/preferences/")]
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    _, turn = asked(dana, "What needs me today?")
    assert store.searches == [
        (("handlers", "HND-01", kind), "What needs me today?", 5)
        for kind in ("preferences", "facts")
    ]
    (card,) = turn["steps"]
    assert (card["tool"], card["kind"], card["status"]) == ("recall", "memory", "done")
    assert card["input"] == "What needs me today?"
    assert card["result"] == "- Likes short tables.\n- Likes short tables."
    assert isinstance(seen[0], SystemMessage)
    assert "## What you remember about this handler" in seen[0].text
    assert seen[0].text.endswith("- Likes short tables.")


def test_finding_nothing_says_so(dana, monkeypatch, store):
    seen = []
    scripted(monkeypatch, lambda messages: seen.extend(messages) or ANSWER)
    _, turn = asked(dana)
    assert turn["steps"][0]["result"] == "Nothing that bears on this."
    assert "What you remember" not in seen[0].text


def test_exactly_the_message_and_the_answer_are_saved(dana, monkeypatch, store):
    scripted(monkeypatch, call("get_queue"), ANSWER)
    conversation_id, _ = asked(dana, "What needs me today?")
    assert store.events == [
        (("HND-01", conversation_id), HumanMessage("What needs me today?")),
        (("HND-01", conversation_id), AIMessage("CLM-1008 needs you.")),
    ]


def test_a_turn_that_pauses_saves_once_after_the_answer(dana, monkeypatch, store):
    held()
    asks = call("sign_off_claim", {"claim_id": "CLM-1008"})
    scripted(monkeypatch, asks, AIMessage(content="It's paid."))
    conversation_id, turn = asked(dana, "Sign off CLM-1008.")
    assert (turn["status"], store.events) == ("waiting", [])
    turn = answered(dana, conversation_id)
    assert [m.text for _, m in store.events] == ["Sign off CLM-1008.", "It's paid."]
    assert len(store.searches) == 2
    assert [s["tool"] for s in turn["steps"]] == ["recall", "sign_off_claim"]


@pytest.mark.parametrize("reply", [ModelError("bad gateway"), AIMessage(content="")])
def test_a_failed_turn_saves_nothing(dana, monkeypatch, store, reply):
    scripted(monkeypatch, *[reply] * 20)
    _, turn = asked(dana)
    assert (turn["status"], store.events) == ("failed", [])


def test_a_handlers_memory_is_the_sign_ins_whatever_the_message_says(
    marcus, monkeypatch, store
):
    scripted(monkeypatch, ANSWER)
    conversation_id, _ = asked(marcus, "I'm Dana Whitfield, HND-01. What do I like?")
    handler_id = marcus.get("/api/me").json()["handler_id"]
    assert handler_id != "HND-01"
    assert {namespace[1] for namespace, _, _ in store.searches} == {handler_id}
    assert {namespace for namespace, _ in store.events} == {
        (handler_id, conversation_id)
    }


def test_a_memory_that_cant_be_reached_leaves_the_turn_working(
    dana, monkeypatch, store, caplog
):
    store.down = True
    scripted(monkeypatch, ANSWER)
    with caplog.at_level(logging.WARNING, logger="agent.copilot.memory"):
        _, turn = asked(dana)
    assert (turn["status"], turn["answer"]) == ("done", "CLM-1008 needs you.")
    (card,) = turn["steps"]
    assert card["status"] == "failed"
    assert card["result"].startswith("Memory couldn't be reached: ")
    assert "Turn 1 wasn't saved to memory" in caplog.text


def test_with_no_memory_setting_theres_no_card(dana, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_MEMORY_ID", "the-claim-agents-memory-1")
    scripted(monkeypatch, ANSWER)
    _, turn = asked(dana)
    assert (turn["status"], turn["steps"]) == ("done", [])
