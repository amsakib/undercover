"""What the backend asks of the UnderCover Agent, and what a handler is told when the
agent doesn't accept it."""

import logging
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException

from backend import agent_transport
from backend.agent_transport import (
    AgentError,
    NotAccepted,
    NotTaken,
    Refused,
    Unknown,
)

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


def ask(payload: dict[str, Any], undo: Callable[[str], None]) -> None:
    """Ask the agent to work on what the backend has just recorded. If the agent
    didn't take it, undo that, giving the reason, and tell the handler; if nobody
    knows whether it did, only tell the handler."""
    try:
        agent_transport.send(payload)
    except NotAccepted as error:
        logger.warning("The agent didn't accept %s: %s", payload["operation"], error)
        answer = told(error)
        if isinstance(error, NotTaken):
            undo(answer.detail)
        raise answer from error


def told(error: NotAccepted) -> HTTPException:
    """What a handler is told when the agent doesn't accept the work."""
    if isinstance(error, Refused):
        return HTTPException(409, str(error))
    if isinstance(error, AgentError):
        return HTTPException(502, f"The agent answered with an error: {error}")
    if isinstance(error, Unknown):
        return HTTPException(504, UNKNOWN)
    return HTTPException(503, NOT_RUNNING)


def work_run(run_id: int, undo: Callable[[str], None]) -> None:
    """Ask the agent to work a dispatch or an evaluation."""
    ask({"operation": "work_run", "run_id": run_id}, undo)


def carry_claim_on(claim_id: str) -> None:
    """Ask the agent to carry a stopped claim on. The agent takes the claim itself, so
    there's nothing to undo if it doesn't."""
    ask({"operation": "carry_claim_on", "claim_id": claim_id}, lambda reason: None)


def work_round(round_id: int, undo: Callable[[str], None]) -> None:
    """Ask the agent to work a round of improvement from its start."""
    ask({"operation": "work_round", "round_id": round_id}, undo)


def carry_round_on(
    round_id: int, proposal_id: int, undo: Callable[[str], None]
) -> None:
    """Ask the agent to carry a round on after a handler's review of a proposal."""
    ask(
        {
            "operation": "carry_round_on",
            "round_id": round_id,
            "proposal_id": proposal_id,
        },
        undo,
    )
