"""The steps a claim's activity shows, turned from each update of the claim graph.

Each step is a kind, a line of text and any detail the dashboard shows: a
lookup in the context layer with its file, a search of memory with what it
found, or who refused a tool call. Tool calls are named as the claim's route
names them.
"""

import json
from collections.abc import Iterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from agent.context_tools import RouteName
from agent.tools import refused_by, route_name

STEP_TEXT_LIMIT = 1000

Step = tuple[str, str, dict[str, Any] | None]


def shortened(text: str) -> str:
    """A tool's answer, cut to fit a step."""
    if len(text) > STEP_TEXT_LIMIT:
        return text[:STEP_TEXT_LIMIT] + "..."
    return text


def tool_step(message: ToolMessage, route: RouteName) -> Step:
    """A tool's answer as a step: a refusal, a lookup, a memory search or a
    result."""
    tool = message.name or ""
    name = route_name(route, tool)
    text = shortened(message.text)
    found = message.artifact
    if message.status == "error":
        return ("refusal", f"{name}: {text}", {"by": refused_by(tool, message.text)})
    if isinstance(found, dict) and "lookup" in found:
        return ("lookup", found["subject"], found | {"tool": name, "answer": text})
    if isinstance(found, dict) and found.get("memory") == "search":
        memories = found["memories"]
        what = f"{len(memories)} memories" if memories else "nothing"
        return ("memory_search", f'"{found["query"]}": found {what}', found)
    return ("tool_result", f"{name}: {text}", None)


def steps(message: BaseMessage, route: RouteName) -> list[Step]:
    """Turn one message from the agent into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        return [tool_step(message, route)]
    found: list[Step] = []
    if message.text:
        found.append(("message", str(message.text), None))
    if isinstance(message, AIMessage):
        found.extend(
            (
                "tool_call",
                f"{route_name(route, c['name'])} {json.dumps(c['args'])}",
                None,
            )
            for c in message.tool_calls
        )
    return found


def node_steps(node: str, update: Any, route: RouteName) -> Iterator[Step]:
    """The steps one node's update shows on the claim."""
    if node == "__interrupt__":
        yield ("message", "Waiting for a handler's sign-off.", None)
        return
    if node == "sign_off":
        signed = "Signed off and paid by the handler."
        again = "Deciding the claim again with the handler's note."
        yield ("message", signed if update["decision"] else again, None)
        return
    for written in update if isinstance(update, list) else [update]:
        if node == "check":
            yield ("check", written["check"], None)
        for message in (written or {}).get("messages", []):
            yield from steps(message, route)
        if node == "pay":
            yield ("message", paid(written), None)
        if node == "remember":
            yield saved(written)


def paid(written: dict[str, Any]) -> str:
    """What the pay node did: paid the payout, or held it for a sign-off."""
    if written["status"] == "awaiting_signoff":
        return "The Gateway refused the payment, so it waits for a handler's sign-off."
    return "Paid the approved payout."


def saved(written: dict[str, Any]) -> Step:
    """What the remember node saved to the customer's memory, if anything."""
    if written["memory"]:
        return ("memory_save", written["memory"], None)
    return ("error", "Memory couldn't be reached, so nothing was saved.", None)
