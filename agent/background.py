"""Work the agent does in the background, after it has answered the request for it.

Each piece has a thread of its own, and is registered with the AgentCore app until
it ends: the AgentCore app's ping says busy meanwhile, which keeps a session on
AgentCore Runtime going as long as its work. UnderCover's app is told each minute that
the work is still going.
"""

import threading
from collections.abc import Callable

from bedrock_agentcore import BedrockAgentCoreApp

from agent.heartbeat import heartbeat


def start(
    app: BedrockAgentCoreApp,
    name: str,
    work: Callable[[], str],
    tell: Callable[[], object],
) -> None:
    """Register a piece of work and start it, telling UnderCover's app each minute that
    it's going, and log the line it ends with or the error that ended it."""
    task = app.add_async_task(name)

    def run() -> None:
        try:
            with heartbeat(tell):
                app.logger.info("%s ended: %s", name, work())
        except Exception:
            app.logger.exception("%s stopped with an error", name)
        finally:
            app.complete_async_task(task)

    threading.Thread(target=run, name=name).start()
