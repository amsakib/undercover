"""A stand-in for the agent for the end-to-end tests, on port 8003.

It records each payload the backend posts to /invocations, accepts it as the agent
does, and works nothing.
"""

from typing import Any

import uvicorn
from fastapi import FastAPI

app = FastAPI(title="Agent stand-in")
payloads: list[dict[str, Any]] = []


@app.get("/ping", operation_id="ping")
def ping() -> dict[str, str]:
    """Check that the stand-in is running."""
    return {"status": "Healthy"}


@app.post("/invocations", operation_id="invoke")
def invoke(payload: dict[str, Any]) -> dict[str, bool]:
    """Record a payload and accept it."""
    payloads.append(payload)
    return {"accepted": True}


@app.get("/payloads", operation_id="list_payloads")
def list_payloads() -> list[dict[str, Any]]:
    """List the payloads the backend sent, in order."""
    return payloads


uvicorn.run(app, port=8003)
