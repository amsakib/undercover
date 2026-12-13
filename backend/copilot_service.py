"""What the backend asks of the UnderCover Copilot, and what a handler is told when the
Copilot doesn't take it.

Each payload carries the handler's sign-in. It goes nowhere else: the records and the
log name only the operation.
"""

import logging
from typing import Any

from backend import agent_transport
from backend.agent_transport import AgentError, NotAccepted, NotTaken, Refused

NOT_RUNNING = "The Copilot isn't running"

logger = logging.getLogger(__name__)


def told(error: NotTaken) -> str:
    """What a handler is told when the Copilot doesn't take their message or answer."""
    if isinstance(error, Refused):
        return str(error)
    if isinstance(error, AgentError):
        return f"The Copilot answered with an error: {error}"
    return NOT_RUNNING


def ask(conversation_id: str, payload: dict[str, Any]) -> str | None:
    """Ask the Copilot to go on with a conversation, and say why it didn't take the
    work, if it didn't. When nobody knows, the turn is left working until it's heard
    from or stopped."""
    try:
        agent_transport.send_to_copilot(payload, conversation_id)
    except NotAccepted as error:
        logger.warning("The Copilot didn't accept %s: %s", payload["operation"], error)
        return told(error) if isinstance(error, NotTaken) else None
    return None


def work_turn(
    conversation_id: str, turn_id: int, message: str, sign_in: str
) -> str | None:
    """Ask the Copilot to work a turn on a handler's message."""
    payload = {
        "operation": "work_turn",
        "conversation_id": conversation_id,
        "turn_id": turn_id,
        "message": message,
        "sign_in": sign_in,
    }
    return ask(conversation_id, payload)


def answer_confirmation(
    conversation_id: str, turn_id: int, confirmed: bool, sign_in: str
) -> str | None:
    """Ask the Copilot to carry a turn on with a handler's answer to its
    confirmation."""
    payload = {
        "operation": "answer_confirmation",
        "conversation_id": conversation_id,
        "turn_id": turn_id,
        "confirmed": confirmed,
        "sign_in": sign_in,
    }
    return ask(conversation_id, payload)
