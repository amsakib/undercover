"""The steps a claim's activity shows, turned from each update of the claim graph."""

import json
from collections.abc import Iterator
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

STEP_TEXT_LIMIT = 1000


def steps(message: BaseMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent into the steps the dashboard shows."""
    if isinstance(message, ToolMessage):
        text = message.text
        if len(text) > STEP_TEXT_LIMIT:
            text = text[:STEP_TEXT_LIMIT] + "..."
        return [("tool_result", f"{message.name}: {text}")]
    found: list[tuple[str, str]] = []
    if message.text:
        found.append(("message", str(message.text)))
    if isinstance(message, AIMessage):
        found.extend(
            ("tool_call", f"{c['name']} {json.dumps(c['args'])}")
            for c in message.tool_calls
        )
    return found


def node_steps(node: str, update: Any) -> Iterator[tuple[str, str]]:
    """The steps one node's update shows on the claim."""
    if node == "__interrupt__":
        yield ("message", "Waiting for a handler's sign-off.")
        return
    for written in update if isinstance(update, list) else [update]:
        if node == "check":
            yield ("check", written["check"])
        for message in (written or {}).get("messages", []):
            yield from steps(message)
        if node == "pay":
            yield ("message", paid(written))
        if node == "remember":
            yield saved(written)
    if node == "sign_off":
        yield ("message", "Signed off and paid by the handler.")


def paid(written: dict[str, Any]) -> str:
    """What the pay node did: paid the payout, or held it for a sign-off."""
    if written["status"] == "awaiting_signoff":
        return "The Gateway refused the payment, so it waits for a handler's sign-off."
    return "Paid the approved payout."


def saved(written: dict[str, Any]) -> tuple[str, str]:
    """What the remember node saved to the customer's memory, if anything."""
    if written["memory"]:
        return ("memory_save", written["memory"])
    return ("error", "Memory couldn't be reached, so nothing was saved.")
