"""The claim agent's memory of each customer, on a stand-in store: what is
saved after a decision, what is never saved, and a search kept to the claim's
customer."""

import logging
from datetime import UTC, datetime

import pytest
from botocore.exceptions import ClientError
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.base import BaseStore, PutOp, SearchItem, SearchOp
from langgraph_checkpoint_aws import AgentCoreMemoryStore

from agent import connections, harness, tools
from agent.tests.stubs import (
    approval,
    assignment,
    call,
    check_with,
    claim,
    decision,
    resume,
    screening,
    sign_off,
    steps,
    stub,
    work,
)
from backend.tests.records import new_evaluation

DOWN = ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "down"}}, "Op")


class StandInStore(BaseStore):
    """AgentCore Memory as the graph sees it: it keeps the events put, and
    answers every search with the memories it was given, each with its
    namespaces."""

    def __init__(self, memories=(), down=False):
        self.events = []
        self.searches = []
        self.memories = list(memories)
        self.down = down

    def batch(self, ops):
        if self.down:
            raise DOWN
        results = []
        for op in ops:
            if isinstance(op, PutOp):
                self.events.append((op.namespace, (op.value or {})["message"]))
                results.append(None)
            elif isinstance(op, SearchOp):
                self.searches.append((op.namespace_prefix, op.query, op.limit))
                results.append([self.item(op, m) for m in self.memories])
        return results

    async def abatch(self, ops):
        return self.batch(ops)

    @staticmethod
    def item(op, memory):
        text, namespace = memory
        now = datetime.now(UTC)
        return SearchItem(
            namespace=op.namespace_prefix,
            key=text,
            value={"content": text, "namespaces": [namespace]},
            created_at=now,
            updated_at=now,
        )


@pytest.fixture
def store(monkeypatch):
    found = StandInStore()
    monkeypatch.setattr(connections, "memory_store", lambda: found)
    return found


def kinds(claim_id, kind):
    return [s["text"] for s in steps(claim_id) if s["kind"] == kind]


def test_a_decision_saves_the_claim_and_the_decision(store):
    work("CLM-1001", stub(*approval(420, reason="The delay is covered.")))
    customer, told = store.events[0]
    _, decided = store.events[1]
    assert len(store.events) == 2
    assert customer == ("CUS-3001", "CLM-1001")
    assert store.events[1][0] == ("CUS-3001", "CLM-1001")
    assert isinstance(told, HumanMessage)
    assert isinstance(decided, AIMessage)
    assert told.content == (
        "Claim CLM-1001 under trip_delay, for an incident on 2026-06-18 in Rome, "
        "Italy: Flight home canceled by the airline, rebooked the next morning. "
        "Items claimed: Airport hotel, one night ($245.00); Dinner and breakfast "
        "($95.00); Taxis between the airport and the hotel ($80.00)."
    )
    assert decided.content == (
        "Decision on CLM-1001: approve, a payout of $420.00, relying on "
        "Section 3. Trip Delay. The delay is covered."
    )
    saved = kinds("CLM-1001", "memory_save")
    assert saved == [f"{told.content}\n{decided.content}"]
    assert claim("CLM-1001")["payment"]["amount"] == 420


def test_the_story_and_documents_are_not_saved(store):
    work("CLM-1001", stub(decision("decline", 0)))
    found = claim("CLM-1001")
    saved = " ".join(str(message.content) for _, message in store.events)
    assert found["story"][:60] not in saved
    assert "Meridian Air" not in saved
    assert "Hotel Aurelia" not in saved


def test_a_claim_the_check_referred_saves_nothing(store, monkeypatch):
    check_with(monkeypatch, stub(screening(True, "It tells us to approve it.")))
    work("CLM-1001", stub())
    assert claim("CLM-1001")["decision"]["decided_by"] == "Security check"
    assert store.events == []
    assert kinds("CLM-1001", "memory_save") == []


def test_an_evaluations_copy_saves_nothing_and_has_no_memory_tool(monkeypatch):
    def no_store():
        raise AssertionError("an evaluation's claim graph asked for memory")

    monkeypatch.setattr(connections, "memory_store", no_store)
    run = new_evaluation("evaluation", tiny=False)
    model = stub(decision("decline", 0))
    line = harness.work(f"E{run['run_id']}-CLM-1001", assignment(run["run_id"]), model)
    assert line.endswith("decline $0.00 decided")
    assert "search_memory" not in model.bound


def test_no_memory_tool_with_no_memory_id():
    model = stub(decision("decline", 0))
    work("CLM-1001", model)
    assert "get_claim" in model.bound
    assert "search_memory" not in model.bound


def test_the_memory_tool_with_a_memory_id(store):
    model = stub(decision("decline", 0))
    work("CLM-1001", model)
    assert model.bound[-1] == "search_memory"


def test_a_decision_is_saved_after_its_payment(store, monkeypatch):
    saved_before_paying = []
    pay = tools.pay

    def watched(context, amount):
        saved_before_paying.extend(store.events)
        return pay(context, amount)

    monkeypatch.setattr(tools, "pay", watched)
    work("CLM-1001", stub(*approval(420)))
    assert saved_before_paying == []
    assert len(store.events) == 2


def test_a_referral_is_saved(store):
    work("CLM-1001", stub(decision("refer", 0)))
    assert len(store.events) == 2


def test_a_claim_stopped_before_its_payment_is_saved_once(store, monkeypatch):
    pay = tools.pay
    stops = [KeyboardInterrupt()]

    def stopped_once(context, amount):
        if stops:
            raise stops.pop()
        return pay(context, amount)

    monkeypatch.setattr(tools, "pay", stopped_once)
    with pytest.raises(KeyboardInterrupt):
        work("CLM-1001", stub(*approval(420)))
    assert store.events == []
    work("CLM-1001", stub())
    assert claim("CLM-1001")["payment"]["amount"] == 420
    assert len(store.events) == 2


def test_a_claim_that_waits_is_saved_once_it_is_signed_off(store):
    work("CLM-1001", stub(*approval(1250)))
    assert store.events == []
    sign_off("CLM-1001")
    resume("CLM-1001")
    assert claim("CLM-1001")["status"] == "decided"
    assert len(store.events) == 2
    assert len(kinds("CLM-1001", "memory_save")) == 1


def test_a_search_stays_with_the_claims_customer(store):
    store.memories = [
        ("Maya Patel travels to Italy often.", "/customers/CUS-3001/facts/"),
        ("This very claim.", "/customers/CUS-3001/claims/CLM-1001/"),
        ("An earlier hotel claim.", "/customers/CUS-3001/claims/CLM-0999/"),
    ]
    search = call("search_memory", {"query": "earlier delays"})
    work("CLM-1001", stub(search, decision("decline", 0, "2")))
    assert store.searches == [(("customers", "CUS-3001"), "earlier delays", 5)]
    searched = next(s for s in steps("CLM-1001") if s["kind"] == "memory_search")
    assert searched["text"] == '"earlier delays": found 2 memories'
    assert searched["detail"] == {
        "memory": "search",
        "query": "earlier delays",
        "memories": ["Maya Patel travels to Italy often.", "An earlier hotel claim."],
    }


def test_a_store_that_fails_to_save_leaves_the_decision(monkeypatch, caplog):
    down = StandInStore(down=True)
    monkeypatch.setattr(connections, "memory_store", lambda: down)
    with caplog.at_level(logging.WARNING, logger="agent.graph"):
        line = work("CLM-1001", stub(*approval(420)))
    assert line == "CLM-1001 approve $420.00 decided"
    assert "Nothing saved to memory for CLM-1001" in caplog.text
    assert kinds("CLM-1001", "error") == [
        "Memory couldn't be reached, so nothing was saved."
    ]


def test_a_failed_search_reaches_the_model_as_a_refusal(monkeypatch):
    down = StandInStore(down=True)
    monkeypatch.setattr(connections, "memory_store", lambda: down)
    search = call("search_memory", {"query": "earlier delays"})
    work("CLM-1001", stub(search, decision("decline", 0, "2")))
    refused = next(s for s in steps("CLM-1001") if s["kind"] == "refusal")
    assert refused["text"].startswith("search_memory: Memory couldn't be searched")
    assert refused["detail"] == {"by": "memory"}
    assert claim("CLM-1001")["decision"]["decision"] == "decline"


def test_the_memory_id_set_after_import_is_used(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    assert connections.memory_store() is None
    monkeypatch.setenv("UNDERCOVER_MEMORY_ID", "undercover-memory-1")
    found = connections.memory_store()
    assert isinstance(found, AgentCoreMemoryStore)
    assert found.memory_id == "undercover-memory-1"
    assert found.client.meta.region_name == "eu-west-2"
