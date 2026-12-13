"""Waiting for a dispatch or an evaluation to end, in code and with no call to the
model.

A wait lasts 15 minutes at most. All of a turn's waiting ends 18 minutes after it
started, before our app calls it stopped at 20 and before its sign-in runs out."""

import logging
from time import monotonic as clock
from time import sleep
from typing import Any

from pydantic import SecretStr

from agent.api import FAILED
from agent.copilot import api

CHECK_EVERY = 3.0
LONGEST_WAIT = 15 * 60.0
ALL_WAITING_ENDS = 18 * 60.0

logger = logging.getLogger(__name__)


def ended_run(
    sign_in: SecretStr, run_id: int, turn_started: float
) -> dict[str, Any] | None:
    """Wait for a run to end and return it, or None when it's still going once the time
    is up. A check that fails is tried again at the next."""
    until = min(clock() + LONGEST_WAIT, turn_started + ALL_WAITING_ENDS)
    while True:
        try:
            run = api.run(sign_in, run_id)
            if run["status"] != "running":
                return run
        except FAILED as error:
            logger.warning("A check on run %s failed: %s", run_id, error)
        if clock() >= until:
            return None
        sleep(CHECK_EVERY)
