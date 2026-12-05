"""Scripted models and helpers for the agent's tests. No test calls a model."""

from collections.abc import Iterator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agent import api, connections, harness

USAGE = {"input_tokens": 1000, "output_tokens": 50, "total_tokens": 1050}
COST = 0.002


class StubModel(BaseChatModel):
    """A chat model that gives scripted replies, or raises a scripted error."""

    replies: Iterator[Any]

    @property
    def _llm_type(self):
        return "stub"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        reply = next(self.replies)
        if isinstance(reply, BaseException):
            raise reply
        message = reply.model_copy(
            update={
                "usage_metadata": USAGE,
                "response_metadata": {"token_usage": {"cost": COST}},
            }
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


def stub(*replies):
    return StubModel(replies=iter(replies))


def call(name, args=None, n="1"):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args or {}, "id": n}]
    )


def decision(kind, payout, n="2"):
    return call(
        "record_decision",
        {
            "decision": kind,
            "payout": payout,
            "reasons": "Covered by the wording.",
            "policy_section": "Section 3. Trip Delay",
        },
        n,
    )


def declines():
    return stub(decision("decline", 0), AIMessage(content="Declined."))


def claim(claim_id):
    return api.claim(claim_id)


def steps(claim_id):
    return api.request("GET", f"/claims/{claim_id}/steps")


def assignment(run_id=None, keep_waiting=True, round_id=None):
    return harness.Assignment(run_id, round_id, keep_waiting, api.current_version())


def work(claim_id, llm=None, run_id=None):
    """Work a claim as a dispatch does, on a scripted model."""
    return harness.work(claim_id, assignment(run_id), llm)


def on_model(monkeypatch, make):
    """Give every claim agent a scripted model, built by make()."""
    monkeypatch.setattr(connections, "chat_model", lambda model, effort: make())
