"""Work the agent does in the background, after it has answered the request for it.

Each piece has a thread of its own, and is registered with the AgentCore app until
it ends: the app's ping says busy meanwhile, which keeps a session on AgentCore
Runtime going as long as its work.
"""

import threading
from collections.abc import Callable

from bedrock_agentcore import BedrockAgentCoreApp


def start(app: BedrockAgentCoreApp, name: str, work: Callable[[], str]) -> None:
    """Register a piece of work and start it, logging the line it ends with or the
    error that ended it."""
    task = app.add_async_task(name)

    def run() -> None:
        try:
            app.logger.info("%s ended: %s", name, work())
        except Exception:
            app.logger.exception("%s stopped with an error", name)
        finally:
            app.complete_async_task(task)

    threading.Thread(target=run, name=name).start()
