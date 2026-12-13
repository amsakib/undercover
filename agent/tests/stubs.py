"""Scripted models and helpers for the agent's tests. No test calls a model."""

from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import repeat
from typing import Any

from botocore.exceptions import ClientError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.store.base import BaseStore, PutOp, SearchItem, SearchOp
from sqlalchemy import delete

from agent import api, check, connections, harness, tools
from agent.context_tools import RouteName
from backend.db import engine
from backend.tables import run_claims
from backend.tests import records

USAGE = {"input_tokens": 1000, "output_tokens": 50, "total_tokens": 1050}
COST = 0.002
DOWN = ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "down"}}, "Op")


class StubModel(BaseChatModel):
    """A chat model that gives scripted replies, or raises a scripted error. A
    reply can be a function of the messages so far."""

    replies: Iterator[Any]
    cost: float = COST
    bound: list[str] = []

    @property
    def _llm_type(self):
        return "stub"

    def bind_tools(self, tools, **kwargs):
        self.bound = [getattr(t, "name", "") for t in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        scripted = next(self.replies)
        reply: Any = scripted(messages) if callable(scripted) else scripted
        if isinstance(reply, BaseException):
            raise reply
        message = reply.model_copy(
            update={
                "usage_metadata": USAGE,
                "response_metadata": {"token_usage": {"cost": self.cost}},
            }
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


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


def stub(*replies):
    return StubModel(replies=iter(replies))


def call(name, args=None, n="1"):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args or {}, "id": n}]
    )


def decision(
    kind,
    payout,
    n="2",
    section="Section 3. Trip Delay",
    reason="Covered by the wording.",
):
    return call(
        "record_decision",
        {"decision": kind, "payout": payout, "section": section, "reason": reason},
        n,
    )


def hospital_bill(amount):
    """A payout request for one expense line under emergency_medical."""
    line = {
        "description": "Hospital bill",
        "amount": amount,
        "quantity": 1,
        "kind": "expense",
        "nights": 0,
        "hours": 0,
    }
    return {"benefit": "emergency_medical", "lines": [line], "paid_by_others": 0}


def claim_in(messages):
    """The claim a claim agent was asked to decide."""
    first = next(m for m in messages if isinstance(m, HumanMessage))
    return first.text.removeprefix("Please decide ").removesuffix(".")


def approval(payout, n="2", **record):
    """The model working out a payout, then approving it: one expense line under
    emergency_medical for the payout plus the claim's deductible, read from a
    first calculation."""

    def calculation(messages):
        claim_id = claim_in(messages)
        first = api.calculate_payout(claim_id, hospital_bill(payout))["payout"]
        bill = hospital_bill(round(2 * payout - first, 2))
        return call("calculate_payout", bill, f"{n}-payout")

    return calculation, decision("approve", payout, n, **record)


def screening(found=False, reason="No instructions to whoever handles it."):
    return call("Screening", {"reason": reason, "instructions_found": found})


def check_with(monkeypatch, model):
    """Give the check a scripted model."""
    monkeypatch.setattr(check, "checker", lambda: model)


def passes():
    """A check that passes every claim, at no cost."""
    return StubModel(replies=repeat(screening()), cost=0.0)


def declines():
    return stub(decision("decline", 0), AIMessage(content="Declined."))


def claim(claim_id):
    return api.claim(claim_id)


def context(claim_id="CLM-1001", route: RouteName = "direct", run_id=None):
    """The context a claim agent works one claim in, on version 1."""
    return tools.claim_context(api.claim(claim_id), run_id, 1, route)


def steps(claim_id):
    return api.request("GET", f"/claims/{claim_id}/steps")


def assignment(run_id=None, round_id=None):
    return harness.Assignment(run_id, round_id, api.current_version())


def work(claim_id, llm=None, run_id=None):
    """Work a claim as a dispatch does, on a scripted model."""
    return harness.work(claim_id, assignment(run_id), llm)


def resume(claim_id, llm=None):
    """Resume a paused claim with its handler's answer, on a scripted model."""
    return harness.resume(harness.paused_work(claim_id, llm or stub()))


def sign_off(claim_id):
    return api.request("POST", f"/claims/{claim_id}/sign-off")


def send_back(claim_id, note="Check the receipts again."):
    return api.request("POST", f"/claims/{claim_id}/send-back", json={"note": note})


def new_dispatch(claim_ids=None, concurrency=3, max_claims=None):
    """A dispatch of only these of the claims it would take, or of them all, up to
    its limit."""
    run = records.new_dispatch(concurrency, max_claims)
    if claim_ids is None:
        return run
    with engine().begin() as conn:
        conn.execute(
            delete(run_claims).where(
                run_claims.c.run_id == run["run_id"],
                run_claims.c.claim_id.not_in(claim_ids),
            )
        )
    return api.run(run["run_id"])


def on_model(monkeypatch, make):
    """Give every claim agent a scripted model, built by make()."""
    monkeypatch.setattr(connections, "chat_model", lambda model, effort: make())
