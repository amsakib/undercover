"""The UnderCover Agent's service: picks claims back up after a sign-off.

`npm run dev` starts it on port 8002 beside the backend and the dashboard. The
backend calls it once a handler's sign-off is saved. On startup it carries on
with any claim signed off while it was down. It works one claim at a time.
"""

import logging
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from agent import api, harness

BACKEND_WAIT_SECONDS = 30

logger = logging.getLogger("uvicorn.error")


def resume(claim_id: str) -> None:
    """Carry on with one claim and log where it ended up."""
    try:
        logger.info(harness.work(claim_id, None, True))
    except harness.PASSED_ON as error:
        logger.warning("%s stays in progress: %s", claim_id, error)


def pick_up_signed_off() -> None:
    """Carry on with the claims signed off while the service was down."""
    for _ in range(BACKEND_WAIT_SECONDS):
        if api.backend_up():
            break
        time.sleep(1)
    for claim in harness.signed_off():
        resume(claim["claim_id"])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the one worker with the checkpointer open, so a sign-off is picked up
    at once, and let it finish the claim it is on at shutdown."""
    app.state.worker = ThreadPoolExecutor(max_workers=1)
    app.state.worker.submit(harness.checkpointer)
    app.state.worker.submit(pick_up_signed_off)
    yield
    app.state.worker.shutdown(wait=True, cancel_futures=True)


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/claims/{claim_id}/resume", status_code=202, operation_id="resume_claim")
def resume_claim(claim_id: str, request: Request) -> dict[str, str]:
    """Pick a signed-off or stopped claim back up, in the background."""
    request.app.state.worker.submit(resume, claim_id)
    return {"status": "accepted"}
