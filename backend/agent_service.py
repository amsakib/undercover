"""What the backend asks of the UnderCover Agent, and what a handler is told when the
agent doesn't accept it."""

import logging
from typing import Any

from fastapi import HTTPException

from backend import agent_transport
from backend.agent_transport import AgentError, NotAccepted, Refused, Unknown

NOT_RUNNING = "The agent's service is not running"
UNKNOWN = (
    "The agent didn't answer in time. Reload the page to see whether it went through."
)

logger = logging.getLogger(__name__)


def resume(claim_id: str) -> None:
    """Ask the agent to pick a claim back up; a sign-off or a send back stands if it
    can't."""
    try:
        agent_transport.send({"operation": "resume_claim", "claim_id": claim_id})
    except NotAccepted as error:
        logger.warning("The agent was not told about %s: %s", claim_id, error)


def start(payload: dict[str, Any]) -> None:
    """Ask the agent to start something, passing on its refusal or its error, or
    saying that it isn't running or didn't answer."""
    try:
        agent_transport.send(payload)
    except NotAccepted as error:
        logger.warning("The agent didn't accept %s: %s", payload["operation"], error)
        raise told(error) from error


def told(error: NotAccepted) -> HTTPException:
    """What a handler is told when the agent doesn't accept the work."""
    if isinstance(error, Refused):
        return HTTPException(409, str(error))
    if isinstance(error, AgentError):
        return HTTPException(502, f"The agent answered with an error: {error}")
    if isinstance(error, Unknown):
        return HTTPException(504, UNKNOWN)
    return HTTPException(503, NOT_RUNNING)


def start_dispatch(concurrency: int) -> None:
    """Ask the agent to start a dispatch with N claim agents at once."""
    start({"operation": "start_dispatch", "concurrency": concurrency})


def start_evaluation(concurrency: int, eval_set: str, tiny: bool) -> None:
    """Ask the agent to start an evaluation of a labelled set, whole or only its tiny
    claims."""
    start(
        {
            "operation": "start_evaluation",
            "concurrency": concurrency,
            "eval_set": eval_set,
            "tiny": tiny,
        }
    )


def start_round(handler_id: str) -> None:
    """Ask the agent to start a round of improvement for a handler."""
    start({"operation": "start_round", "handler_id": handler_id})


def decide_proposal(round_id: int, decision: str, reason: str, handler_id: str) -> None:
    """Pass a handler's approval or rejection of a proposal to the agent."""
    start(
        {
            "operation": "decide_proposal",
            "round_id": round_id,
            "decision": decision,
            "reason": reason,
            "handler_id": handler_id,
        }
    )
