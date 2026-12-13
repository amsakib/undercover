"""The cards the sidebar shows: each tool call recorded with the app as it starts and
as it ends, with what came back or why it didn't.

A call is recorded before its tool runs. So once the app has stopped a turn it refuses
the turn's next step, and the tool never runs.
"""

from collections.abc import Callable
from typing import Any, cast

from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest, ToolInvocationError
from langgraph.types import Command

from agent.api import Refused
from agent.copilot import api
from agent.copilot.tools import KINDS, CopilotContext

INPUT_LIMIT = 80
RESULT_LIMIT = 2000
NOT_THE_MAIN_INPUT = {"note"}
COUNTED = {"claim_agents": "claim agents", "max_claims": "claims at most"}

Answer = ToolMessage | Command[Any]


class TurnOver(Exception):
    """The app won't record any more of this turn, so the turn ends here."""


def shortened(text: str, limit: int) -> str:
    """A text cut to fit its card."""
    return text if len(text) <= limit else f"{text[:limit]}..."


def main_input(arguments: dict[str, Any]) -> str:
    """What a call was about, in a few words, such as CLM-1012 or 10 claim agents."""
    words = []
    for name, value in arguments.items():
        if name in NOT_THE_MAIN_INPUT or value is None or value is False:
            continue
        if name in COUNTED:
            words.append(f"{value} {COUNTED[name]}")
        else:
            words.append(name if value is True else str(value))
    return shortened(" ".join(words), INPUT_LIMIT)


def start(context: CopilotContext, tool: str, arguments: dict[str, Any]) -> int:
    """Record a call as it starts, and return its step's id, or end the turn if the app
    won't have it."""
    step = {
        "tool": tool,
        "kind": KINDS[tool],
        "input": main_input(arguments),
        "arguments": arguments,
    }
    try:
        return api.start_step(context.sign_in, context.turn_id, step)
    except Refused as refusal:
        raise TurnOver(refusal.reason) from refusal


def end(
    context: CopilotContext,
    step_id: int,
    status: str,
    result: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """Record how a call ended."""
    ended = {
        "status": status,
        "result": shortened(result, RESULT_LIMIT),
        "detail": detail,
    }
    try:
        api.end_step(context.sign_in, context.turn_id, step_id, ended)
    except Refused as refusal:
        raise TurnOver(refusal.reason) from refusal


def files_in(answer: ToolMessage) -> dict[str, Any] | None:
    """The files a context-layer answer came from, with their owners."""
    found = answer.artifact
    if isinstance(found, dict) and "files" in found:
        return {"files": found["files"]}
    return None


def attempt(work: Callable[[], Any]) -> tuple[str, Any]:
    """Do some work, and say whether it's done, refused or failed, with its result or
    the reason. Only an error of the turn's own gets through."""
    try:
        return "done", work()
    except Refused as refusal:
        return "refused", refusal.reason
    except ToolInvocationError as error:
        return "failed", str(error)
    except Exception as error:
        return "failed", f"{type(error).__name__}: {error}"


def record_call(
    request: ToolCallRequest, execute: Callable[[ToolCallRequest], Answer]
) -> Answer:
    """Run a tool call, recording it with the app as it starts and as it ends. The
    model is shown a refusal or a failure as the tool's answer, so it can carry on. A
    sign-off's card is left open until the handler has answered it."""
    call = request.tool_call
    context = cast(CopilotContext, request.runtime.context)
    if request.tool is None:
        return execute(request)
    step_id = start(context, call["name"], call["args"])
    status, answer = attempt(lambda: execute(request))
    if status != "done":
        end(context, step_id, status, answer)
        return ToolMessage(
            answer, name=call["name"], tool_call_id=call["id"], status="error"
        )
    if isinstance(answer.artifact, dict) and "card" in answer.artifact:
        return answer.model_copy(
            update={"artifact": answer.artifact | {"step_id": step_id}}
        )
    end(context, step_id, "done", answer.text, files_in(answer))
    return answer
