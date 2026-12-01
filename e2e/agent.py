"""A stand-in for the agent's service for the end-to-end tests, on port 8003.

It records each claim the backend asks it to resume and each run it asks it to
start, and works nothing.
"""

from typing import Any

import uvicorn
from fastapi import FastAPI

app = FastAPI(title="Agent stand-in")
resumed: list[str] = []
starts: list[dict[str, Any]] = []


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the stand-in is running."""
    return {"status": "ok"}


@app.post("/claims/{claim_id}/resume", status_code=202, operation_id="resume_claim")
def resume_claim(claim_id: str) -> dict[str, str]:
    """Record a request to resume a claim."""
    resumed.append(claim_id)
    return {"status": "accepted"}


@app.get("/resumed", operation_id="list_resumed")
def list_resumed() -> list[str]:
    """List the claims the backend asked to resume, in order."""
    return resumed


@app.post("/dispatches", status_code=202, operation_id="start_dispatch")
def start_dispatch(body: dict[str, Any]) -> dict[str, str]:
    """Record a request to start a dispatch."""
    starts.append({"run": "dispatch", **body})
    return {"status": "accepted"}


@app.post("/evaluations", status_code=202, operation_id="start_evaluation")
def start_evaluation(body: dict[str, Any]) -> dict[str, str]:
    """Record a request to start an evaluation."""
    starts.append({"run": "evaluation", **body})
    return {"status": "accepted"}


@app.get("/starts", operation_id="list_starts")
def list_starts() -> list[dict[str, Any]]:
    """List the runs the backend asked to start, in order."""
    return starts


uvicorn.run(app, port=8003)
