"""The agent's word to the app, each minute, that some work is still going."""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from agent import api

INTERVAL_SECONDS = 60.0

logger = logging.getLogger(__name__)


@contextmanager
def heartbeat(tell: Callable[[], object]) -> Iterator[None]:
    """Tell the app each minute until the work inside ends. A word that doesn't
    reach the app is logged, and the work carries on."""
    ended = threading.Event()

    def beat() -> None:
        while not ended.wait(INTERVAL_SECONDS):
            try:
                tell()
            except api.FAILED as error:
                logger.warning("The app wasn't told that work is going: %s", error)

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        ended.set()
        thread.join()
