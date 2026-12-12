"""Getting the agent ready, once in its process, on its first request.

Nothing happens before that request. On AgentCore Runtime every session starts from
one snapshot of the process, so a key or a connection held by then would be shared
by all of them. On Runtime the deployment names the provider of each credential in a
setting AGENTCORE_CREDENTIAL_<NAME>_NAME, and the agent fetches its value from
AgentCore Identity into the setting <NAME>, where `.env` puts it on a laptop.
"""

import os
import random
import re
import threading

from bedrock_agentcore.identity.auth import requires_api_key

from agent import api, connections, improver

CREDENTIAL = re.compile(r"AGENTCORE_CREDENTIAL_(\w+)_NAME")


def providers() -> dict[str, str]:
    """Each credential's setting, with the name of its provider in Identity."""
    named = {CREDENTIAL.fullmatch(name): value for name, value in os.environ.items()}
    return {match[1]: value for match, value in named.items() if match}


def on_runtime() -> bool:
    """Whether the agent runs on AgentCore Runtime, which gives it its credentials'
    providers."""
    return bool(providers())


def fetch(provider: str) -> str:
    """A credential's value from AgentCore Identity, with the token Runtime sends
    with each request."""
    return requires_api_key(provider_name=provider)(lambda api_key: api_key)()


def get_ready() -> None:
    """Give the agent its settings and open its checkpoint pool, then mark any run or
    round left working as stopped."""
    if on_runtime():
        random.seed()
        for setting, provider in providers().items():
            os.environ[setting] = fetch(provider)
    if not os.getenv("UNDERCOVER_API_KEY"):
        raise RuntimeError("UNDERCOVER_API_KEY is missing")
    connections.checkpointer()
    if api.backend_up():
        api.stop_runs()
        improver.stop_working_rounds()


class Readiness:
    """Whether this process has got ready. The first request does it while any others
    wait; if it fails, the next request tries again."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.done = False

    def ensure(self) -> None:
        """Get ready, unless that's done."""
        with self.lock:
            if not self.done:
                get_ready()
                self.done = True
