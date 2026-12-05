"""The one way the backend reaches the UnderCover Agent's service."""

import logging
import os
from typing import Any

import httpx
from fastapi import HTTPException

DEFAULT_AGENT_URL = "http://127.0.0.1:8002"
TIMEOUT_SECONDS = 5

logger = logging.getLogger(__name__)


def agent_url() -> str:
    """The agent's service, from UNDERCOVER_AGENT or on this machine."""
    return os.getenv("UNDERCOVER_AGENT") or DEFAULT_AGENT_URL


def resume(claim_id: str) -> None:
    """Ask the agent to pick a claim back up; a sign-off stands if it can't."""
    try:
        httpx.post(
            f"{agent_url()}/claims/{claim_id}/resume", timeout=TIMEOUT_SECONDS
        ).raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent was not told about %s: %s", claim_id, error)


def start(path: str, body: dict[str, Any]) -> None:
    """Ask the agent's service to start something, passing on its refusal, or
    saying that it is not running."""
    try:
        response = httpx.post(
            f"{agent_url()}{path}", json=body, timeout=TIMEOUT_SECONDS
        )
    except httpx.TransportError as error:
        raise HTTPException(503, "The agent's service is not running") from error
    if response.status_code == httpx.codes.CONFLICT:
        raise HTTPException(response.status_code, response.json()["detail"])
    response.raise_for_status()


def start_dispatch(concurrency: int) -> None:
    """Ask the agent's service to start a dispatch with N claim agents at once."""
    start("/dispatches", {"concurrency": concurrency})


def start_evaluation(concurrency: int, eval_set: str, tiny: bool) -> None:
    """Ask the agent's service to start an evaluation of a labelled set, whole or
    only its tiny claims."""
    start(
        "/evaluations",
        {"concurrency": concurrency, "eval_set": eval_set, "tiny": tiny},
    )


def start_round(handler_id: str) -> None:
    """Ask the agent's service to start a round of improvement for a handler."""
    start("/rounds", {"handler_id": handler_id})


def decide_proposal(round_id: int, decision: str, reason: str, handler_id: str) -> None:
    """Pass a handler's approval or rejection of a proposal to the agent's
    service."""
    start(
        f"/rounds/{round_id}/decisions",
        {"decision": decision, "reason": reason, "handler_id": handler_id},
    )
