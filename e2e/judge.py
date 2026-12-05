"""A stand-in for the judge's Decisions endpoint for the end-to-end tests, on
port 8005. It grades every claim B, 1.85, with the same grounds and not the same
section."""

from typing import Any

import uvicorn
from fastapi import FastAPI

app = FastAPI(title="Judge stand-in")


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the stand-in is running."""
    return {"status": "ok"}


@app.post("/api/alpha/decisions", operation_id="decide")
def decide(body: dict[str, Any]) -> dict[str, Any]:
    """Answer the judge's three questions with a fixed grade."""
    return {
        "answers": {
            "grade": {
                "type": "score",
                "score": 1.85,
                "probabilities": {"0": 0.1, "1": 0.2, "2": 0.45, "3": 0.25},
            },
            "same_grounds": {"type": "noul", "noul": 0.8},
            "same_section": {"type": "noul", "noul": 0.3},
        },
        "model": body["model"],
        "usage": {"input_tokens": 400, "output_tokens": 3, "cost": 0.0004},
    }


uvicorn.run(app, port=8005)
