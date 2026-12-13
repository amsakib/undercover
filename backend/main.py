"""The UnderCover backend: `app` for a web server, `handler` for AWS Lambda.

When the dashboard is built into dashboard/dist, the backend serves it too.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from mangum import Mangum

from backend.routers import (
    agent_api,
    claims,
    configuration,
    conversations,
    customers,
    decisions,
    evaluations,
    handlers,
    payouts,
    recipes,
    reference,
    rounds,
    runs,
    sent_back,
    settings,
    stops,
    success_criteria,
    turns,
    usage,
)

DASHBOARD = Path(__file__).parent.parent / "dashboard" / "dist"

app = FastAPI(title="UnderCover")
for module in (
    agent_api,
    claims,
    configuration,
    conversations,
    customers,
    decisions,
    evaluations,
    handlers,
    payouts,
    recipes,
    reference,
    rounds,
    runs,
    sent_back,
    settings,
    stops,
    success_criteria,
    turns,
    usage,
):
    app.include_router(module.router)


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


app.mount("/", StaticFiles(directory=DASHBOARD, html=True, check_dir=False))

handler = Mangum(app, lifespan="off")
