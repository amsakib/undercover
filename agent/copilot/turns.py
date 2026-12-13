"""Runs one turn of a conversation, or carries one on with the handler's answer to its
confirmation, and tells the app how it ended.

A conversation is one thread, saved after every step, so any Copilot can pick it up
where it was left.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command, StateSnapshot
from pydantic import SecretStr

from agent import connections
from agent.context_tools import chosen_route
from agent.copilot import api, waiting
from agent.copilot.cards import TurnOver
from agent.copilot.graph import (
    MAX_MODEL_CALLS,
    CopilotGraph,
    copilot_graph,
    waiting_sign_offs,
)
from agent.copilot.memory import COPILOT_MEMORY
from agent.copilot.needs import where_things_stand
from agent.copilot.tools import CopilotContext
from agent.graph import ModelCallLimitExceeded

COPILOT_MODEL = "openrouter/free"
COPILOT_EFFORT = "low"
INSTRUCTIONS = Path(__file__).parent / "instructions.md"
REASON_LIMIT = 300
CUT_SHORT = "The turn ended before this finished, so check whether it went through."
STATE_GONE = "The saved conversation is gone, so this can't carry on. Please ask again."

logger = logging.getLogger(__name__)


class CannotGoOn(Exception):
    """A turn has nothing to give the handler, with the reason in plain words."""


@dataclass
class Turn:
    """One turn of a conversation: its context, the Copilot's graph on this turn's
    instructions, and the thread the conversation is saved under."""

    context: CopilotContext
    graph: CopilotGraph
    config: RunnableConfig

    def saved(self) -> StateSnapshot:
        """The conversation as it was last saved."""
        return self.graph.get_state(self.config)


def instructions_for(context: CopilotContext) -> str:
    """The Copilot's instructions for one turn: who it's working for and what they may
    do, and the success criteria with their targets from our records."""
    handler, criteria = context.handler, api.success_criteria(context.sign_in)
    may = "can't" if handler["approval_refused"] else "can"
    return INSTRUCTIONS.read_text(encoding="utf-8").format(
        name=handler["name"],
        role=handler["role"],
        sign_off=f"{may} sign off payouts over the limit and send decisions back",
        approval_limit=f"${criteria['approval_limit']:,.2f}",
        straight_through_target=f"{criteria['straight_through_target']:.0%}",
        accuracy_target=f"{criteria['accuracy_target']:.0%}",
    )


def prepare(sign_in: SecretStr, conversation_id: str, turn_id: int) -> Turn:
    """Get a turn ready for the handler the app says is signed in, or raise
    api.Refused when it doesn't accept the sign-in."""
    context = CopilotContext(
        route=chosen_route(),
        sign_in=sign_in,
        handler=api.signed_in(sign_in),
        conversation_id=conversation_id,
        turn_id=turn_id,
        started=waiting.clock(),
    )
    llm = connections.own_model(COPILOT_MODEL, COPILOT_EFFORT)
    store = connections.memory_store(COPILOT_MEMORY)
    standing = where_things_stand(api.claims(sign_in))
    graph = copilot_graph(llm, instructions_for(context), standing, store)
    return Turn(context, graph, {"configurable": {"thread_id": conversation_id}})


def left_unanswered(messages: list[AnyMessage]) -> list[ToolMessage]:
    """An answer for each tool call that a turn cut short left without one, and for
    each sign-off it left waiting, so the model's provider accepts the conversation."""
    cut_short = [
        message.model_copy(
            update={
                "content": CUT_SHORT,
                "artifact": message.artifact | {"answered": True},
            }
        )
        for message in waiting_sign_offs(messages)
    ]
    last = messages[-1] if messages else None
    if isinstance(last, AIMessage):
        cut_short += [
            ToolMessage(CUT_SHORT, name=c["name"], tool_call_id=c["id"], status="error")
            for c in last.tool_calls
        ]
    return cut_short


def why(error: Exception) -> str:
    """What ended a turn, in a short message for the handler."""
    if isinstance(error, CannotGoOn):
        return str(error)
    if isinstance(error, ModelCallLimitExceeded):
        return f"This needed more than {MAX_MODEL_CALLS} model calls, so it stopped."
    if isinstance(error, ModelRateLimitError):
        return "The model is over its rate limit. Please try again in a minute."
    if isinstance(error, ModelError):
        return f"The model's provider failed: {error}"[:REASON_LIMIT]
    return f"Something went wrong: {type(error).__name__}: {error}"[:REASON_LIMIT]


def spent(state: dict[str, Any]) -> dict[str, Any]:
    """A turn's model calls and their cost so far."""
    return {"model_calls": state.get("model_calls", 0), "cost": state.get("cost", 0.0)}


def settle(context: CopilotContext, state: dict[str, Any]) -> str:
    """Tell the app that a turn waits for a confirmation, or is done with its
    answer."""
    if state.get("__interrupt__"):
        asked = state["__interrupt__"][0].value
        api.pause_turn(context.sign_in, context.turn_id, asked | spent(state))
        return "waiting for a confirmation"
    answer = state["messages"][-1].text.strip()
    if not answer:
        raise CannotGoOn("The model gave an empty answer. Please ask again.")
    api.finish_turn(context.sign_in, context.turn_id, {"answer": answer} | spent(state))
    return "done"


def run(turn: Turn, inputs: Callable[[StateSnapshot], Any]) -> str:
    """Run a turn on what's made of its saved state until it ends or pauses, and tell
    the app which, or why it failed. A turn the app has stopped just ends."""
    context = turn.context
    try:
        state = turn.graph.invoke(
            inputs(turn.saved()), turn.config, context=context, durability="sync"
        )
        return settle(context, state)
    except TurnOver as over:
        return f"stopped, since the app said: {over}"
    except Exception as error:
        logger.exception("Turn %s failed", context.turn_id)
        failure = {"reason": why(error)} | spent(turn.saved().values)
        api.fail_turn(context.sign_in, context.turn_id, failure)
        return "failed"


def work(turn: Turn, message: str) -> str:
    """Work a turn on a handler's message, after whatever an earlier turn left
    unfinished, and say how it ended."""

    def inputs(saved: StateSnapshot) -> dict[str, Any]:
        earlier = left_unanswered(saved.values.get("messages", []))
        messages = [*earlier, HumanMessage(message)]
        return {
            "messages": messages,
            "model_calls": 0,
            "cost": 0.0,
            "recalled": "",
        }

    return run(turn, inputs)


def carry_on(turn: Turn, confirmed: bool) -> str:
    """Carry a turn on from its confirmation with the handler's answer, and say how it
    ended."""

    def inputs(saved: StateSnapshot) -> Command[Any]:
        if not saved.interrupts:
            raise CannotGoOn(STATE_GONE)
        return Command(resume={"confirmed": confirmed})

    return run(turn, inputs)
