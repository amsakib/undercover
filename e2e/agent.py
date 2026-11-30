"""A stand-in for the agent's service for the end-to-end tests, on port 8003.

It records each claim the backend asks it to resume, and pays nothing.
"""

import uvicorn
from fastapi import FastAPI

app = FastAPI(title="Agent stand-in")
resumed: list[str] = []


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


uvicorn.run(app, port=8003)
