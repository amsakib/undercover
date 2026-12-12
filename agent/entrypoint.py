"""The UnderCover Agent as an AgentCore app, the same on a laptop and on AgentCore
Runtime.

`npm run dev` serves it on port 8080, and `runtime/main.py` runs it on Runtime. Each
request posts a payload to /invocations, and /ping says whether work is going. Off
Runtime a request needs the agent's key, apart from a health check; on Runtime AWS
has already checked the caller.
"""

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from bedrock_agentcore import BedrockAgentCoreApp, RequestContext
from starlette.applications import Starlette
from starlette.exceptions import HTTPException

from agent import harness, operations
from agent.readiness import Readiness, on_runtime


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    """Do nothing as the app starts, and tell the harness when it stops, so a claim
    cut off then isn't counted as failed."""
    yield
    harness.stopping.set()


app = BedrockAgentCoreApp(lifespan=lifespan)
readiness = Readiness()


def check_key(headers: dict[str, str] | None) -> None:
    """A 401 unless a request carries the agent's key; with none set, none does."""
    key = os.getenv("UNDERCOVER_API_KEY")
    sent = (headers or {}).get("Authorization", "")
    if not key or not secrets.compare_digest(sent.encode(), f"Bearer {key}".encode()):
        raise HTTPException(401, "The agent's key is missing or wrong")


def is_health_check(payload: Any) -> bool:
    """Whether a payload only asks if the agent is ready."""
    return isinstance(payload, dict) and payload.get("operation") == "health"


@app.entrypoint
def invoke(payload: Any, context: RequestContext) -> dict[str, Any]:
    """Answer one request, once the agent is ready."""
    if not on_runtime() and not is_health_check(payload):
        check_key(context.request_headers)
    readiness.ensure()
    return operations.answer(app, payload)
