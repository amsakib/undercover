"""The one way the backend reaches the UnderCover Agent's service."""

import logging
import os

import httpx

DEFAULT_AGENT_URL = "http://127.0.0.1:8002"

logger = logging.getLogger(__name__)


def resume(claim_id: str) -> None:
    """Ask the agent to pick a claim back up; a sign-off stands if it can't."""
    url = os.getenv("UNDERCOVER_AGENT") or DEFAULT_AGENT_URL
    try:
        httpx.post(f"{url}/claims/{claim_id}/resume", timeout=5).raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("The agent was not told about %s: %s", claim_id, error)
