"""The improver: an agent that proposes better versions of the claim agent's
configuration, and better versions of its own recipe, one round at a time.

A LangChain agent on GPT-6 Luna at medium effort, as in the team's lab. It pauses
before each proposal until a handler approves or rejects it on the dashboard, with
its progress saved, so a round waiting for a handler survives a restart. The
fixed steps of a round are code here: the first evaluations a version still
needs, recording each proposal with the backend, resuming with a handler's
decision, and finishing the round. The backend keeps the records and applies the
rule that keeps or rolls back a version.
"""

import contextvars
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ModelRequest,
    ModelResponse,
    hook_config,
)
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime
from langgraph.types import Command

from agent import api, connections, dispatcher, harness, improver_api

MODEL = "openai/gpt-6-luna"
EFFORT = "medium"
MAX_MODEL_CALLS = 40
INSTRUCTIONS = Path(__file__).parent / "instructions" / "improver.md"
BEGIN = "Please carry out one round of your recipe."
PROPOSALS = {"propose_change": "change", "propose_recipe": "recipe"}


@dataclass
class RoundContext:
    """The round the improver is working in."""

    round_id: int


def round_of(runtime: ToolRuntime[RoundContext]) -> int:
    """The round a tool call belongs to."""
    return runtime.context.round_id


def evaluate(
    found: dict[str, Any], version: int, stage: str, eval_sets: list[str]
) -> str | None:
    """Run a version's evaluations for a round one at a time, recording the stage
    and progress, and return the backend's refusal if it refuses one. Once the
    round is stopped, no more start.

    Each evaluation's dispatcher runs in a fresh context, since a graph compiled
    without a checkpointer otherwise saves into its caller's thread.
    """
    round_id = found["round_id"]
    configuration = api.version(version)
    done = len(found["evaluation_sets"]) - len(eval_sets)
    for number, eval_set in enumerate(eval_sets, start=done + 1):
        if stopped(round_id):
            return None
        try:
            improver_api.record_stage(round_id, stage, number)
            run = improver_api.create_evaluation(
                round_id,
                {
                    "eval_set": eval_set,
                    "version": version,
                    **harness.model_settings(configuration),
                },
            )
        except api.Refused as refusal:
            return str(refusal)
        contextvars.Context().run(dispatcher.dispatch, run)
    return None


def stopped(round_id: int) -> bool:
    """Whether a handler stopped the round."""
    return improver_api.spending(round_id)["stopped"]


@tool
def read_results(runtime: ToolRuntime[RoundContext]) -> str:
    """Read the current version of the claim agent's configuration, its scores,
    its mistakes and weakest explanations on the evaluation set, the earlier
    rounds, the objectives, what's left to spend and the models allowed."""
    return json.dumps(improver_api.results(round_of(runtime)), indent=2)


@tool(parse_docstring=True)
def propose_change(
    instructions: str,
    model: str,
    reasoning_effort: str,
    reason: str,
    runtime: ToolRuntime[RoundContext],
) -> str:
    """Propose a new version of the claim agent's configuration. A handler reviews
    it before it's saved.

    Args:
        instructions: The claim agent's complete instructions
        model: One of the models allowed
        reasoning_effort: A reasoning effort allowed for that model
        reason: Why this change should improve the scores
    """
    saved = improver_api.save_version(
        round_of(runtime),
        {
            "instructions": instructions,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "reason": reason,
        },
    )
    return f"Saved as version {saved['version']}. Run the evaluation next."


@tool
def run_evaluation(runtime: ToolRuntime[RoundContext]) -> str:
    """Run the newest version once on the evaluation set and twice on the held-out
    set, then keep it or roll it back by the rule."""
    round_id = round_of(runtime)
    found = improver_api.round_record(round_id)
    version = found["version_tried"]
    if version is None or found["verdict"] is not None:
        return "There's no new version to evaluate. Propose a change first."
    refusal = evaluate(found, version, "evaluating", found["evaluation_sets"])
    if stopped(round_id):
        return "A handler stopped this round."
    decided = improver_api.record_verdict(round_id)
    verdict = "Kept" if decided["verdict"] == "kept" else "Rolled back"
    return json.dumps(
        {
            "verdict": f"{verdict} version {version}: {decided['why']}.",
            "refused": refusal,
            "held_out_before": decided["before"],
            "held_out_after": decided["after"],
        },
        indent=2,
    )


@tool(parse_docstring=True)
def propose_recipe(recipe: str, reason: str, runtime: ToolRuntime[RoundContext]) -> str:
    """Propose a new version of your recipe for improving the claim agent. A
    handler reviews it before it's saved.

    Args:
        recipe: The complete new recipe
        reason: What this round showed, and why the new recipe should lead to
            better changes
    """
    saved = improver_api.save_recipe(
        round_of(runtime), {"recipe": recipe, "reason": reason}
    )
    return f"Saved as recipe version {saved['version']}."


TOOLS = [read_results, propose_change, run_evaluation, propose_recipe]


class RoundLimits(AgentMiddleware[AgentState[Any], RoundContext]):
    """Ends the improver's run once its round is stopped or has spent its limit,
    records each model call's cost with the round, and turns off parallel tool
    calls so a reply never holds two proposals."""

    @hook_config(can_jump_to=["end"])
    def before_model(
        self, state: AgentState[Any], runtime: Runtime[RoundContext]
    ) -> dict[str, Any] | None:
        found = improver_api.spending(runtime.context.round_id)
        if found["stopped"] or found["left"] <= 0:
            return {"jump_to": "end"}
        return None

    def wrap_model_call(
        self,
        request: ModelRequest[RoundContext],
        handler: Callable[[ModelRequest[RoundContext]], ModelResponse],
    ) -> ModelResponse:
        settings = {**request.model_settings, "parallel_tool_calls": False}
        response = handler(request.override(model_settings=settings))
        for message in response.result:
            if isinstance(message, AIMessage):
                improver_api.record_model_call(
                    request.runtime.context.round_id, connections.usage(message)
                )
        return response


def improver(recipe: str) -> Any:
    """Build the improver with its instructions around the recipe it follows."""
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        HumanInTheLoopMiddleware(
            interrupt_on={
                name: {"allowed_decisions": ["approve", "reject"]} for name in PROPOSALS
            }
        ),
        ModelCallLimitMiddleware(thread_limit=MAX_MODEL_CALLS),
        RoundLimits(),
    ]
    return create_agent(
        model=connections.chat_model(MODEL, EFFORT),
        tools=TOOLS,
        system_prompt=f"{INSTRUCTIONS.read_text(encoding='utf-8')}\n{recipe}",
        middleware=middleware,
        context_schema=RoundContext,
        checkpointer=connections.checkpointer(),
    )


def round_config(found: dict[str, Any]) -> RunnableConfig:
    """A round's thread, with all of its work in one Langfuse session."""
    round_id = found["round_id"]
    return {
        **connections.traced(f"improvement-round-{round_id}", [f"round-{round_id}"]),
        "configurable": {"thread_id": found["thread_id"]},
    }


def run(found: dict[str, Any], inputs: Any) -> str:
    """Run the improver on a round's thread until it proposes or ends, and say which.

    A proposal is recorded with the backend and waits for a handler; one the
    backend refuses, outside the models allowed, goes back to the improver as a
    rejection with the reason. When the improver ends, the round finishes.
    """
    round_id = found["round_id"]
    agent = improver(improver_api.recipe(found["recipe_version"])["text"])
    config = round_config(found)
    context = RoundContext(round_id)
    result = agent.invoke(inputs, config, context=context, durability="sync")
    while "__interrupt__" in result:
        request = result["__interrupt__"][0].value["action_requests"][0]
        proposal = {"kind": PROPOSALS[request["name"]], **request["args"]}
        try:
            improver_api.record_proposal(round_id, proposal)
            return f"round {round_id} waits for a handler"
        except api.Refused as refusal:
            if stopped(round_id):
                return f"round {round_id} was stopped"
            rejection = {"type": "reject", "message": str(refusal)}
            result = agent.invoke(
                Command(resume={"decisions": [rejection]}),
                config,
                context=context,
                durability="sync",
            )
    improver_api.finish_round(round_id)
    return f"round {round_id} is finished"


def start_round(handler_id: str) -> str:
    """Start a round: the first evaluations the current version still needs, then
    the improver."""
    found = improver_api.create_round(handler_id)
    round_id = found["round_id"]
    needed = found["evaluations_needed"]
    if needed:
        refusal = evaluate(found, found["current_version"], "first_evaluations", needed)
        if refusal or stopped(round_id):
            improver_api.finish_round(round_id)
            return f"round {round_id} ended at its first evaluations"
    improver_api.record_stage(round_id, "improver_working", 0)
    return run(found, {"messages": [HumanMessage(BEGIN)]})


def record_decision(round_id: int, decision: str, reason: str, handler_id: str) -> None:
    """Record a handler's approval or rejection with the backend."""
    improver_api.record_decision(
        round_id, {"decision": decision, "reason": reason, "handler_id": handler_id}
    )


def resume(round_id: int, decision: str, reason: str) -> str:
    """Carry on a round from its saved progress with a handler's decision."""
    answer = (
        {"type": "approve"}
        if decision == "approve"
        else {
            "type": "reject",
            "message": f"A handler rejected this: {reason}",
        }
    )
    return run(
        improver_api.round_record(round_id), Command(resume={"decisions": [answer]})
    )


def stop_working_rounds() -> None:
    """Mark the rounds left working by a restart as stopped."""
    improver_api.stop_working_rounds()
