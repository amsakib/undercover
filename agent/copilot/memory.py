"""What the Copilot remembers of each handler, in an AgentCore Memory of its own.

After a turn, two events go under the handler and the conversation: the handler's
message and the Copilot's answer, and nothing else. Memory turns them into notes on the
handler's preferences and on facts they've told us, and a search looks only at those of
the one handler, by the id our app gives for the sign-in. A turn goes on without its
memory when Memory can't be reached."""

import logging

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.base import BaseStore

from agent.copilot import cards
from agent.copilot.tools import RECALL, CopilotContext
from agent.memory import UNREACHABLE

COPILOT_MEMORY = "UNDERCOVER_COPILOT_MEMORY_ID"
KINDS = ("preferences", "facts")
SEARCH_LIMIT = 5

logger = logging.getLogger(__name__)


def search(store: BaseStore, handler_id: str, message: str) -> list[str]:
    """What we remember of a handler that bears on their message."""
    return [
        item.value["content"]
        for kind in KINDS
        for item in store.search(
            ("handlers", handler_id, kind), query=message, limit=SEARCH_LIMIT
        )
    ]


def recall(store: BaseStore, context: CopilotContext, message: str) -> str:
    """Look up what we remember of the turn's handler, recorded as a card, and return
    it as a list."""
    step_id = cards.start(context, RECALL, {"message": message})
    try:
        found = search(store, context.handler["handler_id"], message)
    except UNREACHABLE as error:
        cards.end(context, step_id, "failed", f"Memory couldn't be reached: {error}")
        return ""
    recalled = "\n".join(f"- {note}" for note in found)
    cards.end(context, step_id, "done", recalled or "Nothing that bears on this.")
    return recalled


def remember(
    store: BaseStore, context: CopilotContext, message: str, answer: str
) -> None:
    """Save a turn's message and answer under its handler and its conversation."""
    namespace = (context.handler["handler_id"], context.conversation_id)
    events = {"message": HumanMessage(message), "answer": AIMessage(answer)}
    try:
        for key, event in events.items():
            store.put(namespace, f"{context.turn_id}-{key}", {"message": event})
    except UNREACHABLE as error:
        logger.warning("Turn %s wasn't saved to memory: %s", context.turn_id, error)
