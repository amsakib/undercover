"""The UnderCover backend."""

from fastapi import FastAPI

from backend.routers import (
    claims,
    configuration,
    documents,
    evaluations,
    handlers,
    payouts,
    recipes,
    reference,
    rounds,
    runs,
    settings,
    usage,
)

app = FastAPI(title="UnderCover")
for module in (
    claims,
    configuration,
    documents,
    evaluations,
    handlers,
    payouts,
    recipes,
    reference,
    rounds,
    runs,
    settings,
    usage,
):
    app.include_router(module.router)


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}
