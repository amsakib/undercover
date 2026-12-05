"""The UnderCover Agent's service: starts dispatches and evaluations, and picks
claims back up after a sign-off.

`npm run dev` starts it on port 8002 beside the backend and the dashboard. The
backend calls it to start a run, which it works in the background on a worker of
its own, one run at a time; and once a handler's sign-off is saved, which it
works on a second worker, so a sign-off is paid within seconds even during a
dispatch. On startup it marks any run left running as stopped and carries on
with any claim signed off while it was down.
"""

import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agent import api, connections, dispatcher, harness

BACKEND_WAIT_SECONDS = 30

logger = logging.getLogger("uvicorn.error")


@dataclass
class Workers:
    """The service's two workers, the lock held while a run is going, and the
    claims being resumed after a sign-off, which a dispatch skips."""

    runs: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1))
    resumes: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1))
    running: threading.Lock = field(default_factory=threading.Lock)
    resuming: set[str] = field(default_factory=set)


class DispatchStart(BaseModel):
    concurrency: int = Field(ge=1)


class EvaluationStart(DispatchStart):
    eval_set: str
    tiny: bool


def current_model_settings() -> dict[str, str]:
    """The model and effort the current version runs with, for a run to record."""
    return harness.model_settings(api.current_version())


def resume(workers: Workers, claim_id: str) -> None:
    """Carry on with one claim and log where it ended up."""
    workers.resuming.add(claim_id)
    try:
        logger.info(harness.work(claim_id, harness.current_assignment()))
    except harness.PASSED_ON as error:
        logger.warning("%s stays in progress: %s", claim_id, error)
    finally:
        workers.resuming.discard(claim_id)


def start_up(workers: Workers) -> None:
    """Once the backend answers, mark any run left running as stopped and carry on
    with the claims signed off while the service was down."""
    for _ in range(BACKEND_WAIT_SECONDS):
        if api.backend_up():
            break
        time.sleep(1)
    api.stop_runs()
    for claim in harness.signed_off():
        resume(workers, claim["claim_id"])


def work_run(workers: Workers, create: Callable[[], dict[str, Any]]) -> None:
    """Create a run through the backend and work it, then let the next one start.

    A run that ends with an error is marked as stopped.
    """
    try:
        run = create()
        logger.info("Run %s started", run["run_id"])
        dispatcher.dispatch(run, set(workers.resuming))
        logger.info("Run %s finished", run["run_id"])
    except Exception:
        logger.exception("The run stopped with an error")
    finally:
        api.stop_runs()
        workers.running.release()


def begin(workers: Workers, create: Callable[[], dict[str, Any]]) -> None:
    """Start a run in the background, or refuse while one is going."""
    if not workers.running.acquire(blocking=False):
        raise HTTPException(409, "A dispatch or evaluation is already running")
    workers.runs.submit(work_run, workers, create)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the workers with the checkpointer open, so a sign-off is picked up at
    once, and let them finish what they are on at shutdown."""
    workers = Workers()
    app.state.workers = workers
    workers.resumes.submit(connections.checkpointer)
    workers.resumes.submit(start_up, workers)
    yield
    workers.resumes.shutdown(wait=True, cancel_futures=True)
    workers.runs.shutdown(wait=True, cancel_futures=True)


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/dispatches", status_code=202, operation_id="start_dispatch")
def start_dispatch(start: DispatchStart, request: Request) -> dict[str, str]:
    """Start a dispatch with N claim agents at once; refused while a run is going."""
    begin(
        request.app.state.workers,
        lambda: api.create_dispatch(
            {"concurrency": start.concurrency, **current_model_settings()}
        ),
    )
    return {"status": "accepted"}


@app.post("/evaluations", status_code=202, operation_id="start_evaluation")
def start_evaluation(start: EvaluationStart, request: Request) -> dict[str, str]:
    """Start an evaluation of a labelled set with N claim agents at once; refused
    while a run is going."""
    begin(
        request.app.state.workers,
        lambda: api.create_evaluation(
            {**start.model_dump(), **current_model_settings()}
        ),
    )
    return {"status": "accepted"}


@app.post("/claims/{claim_id}/resume", status_code=202, operation_id="resume_claim")
def resume_claim(claim_id: str, request: Request) -> dict[str, str]:
    """Pick a signed-off or stopped claim back up, in the background."""
    workers = request.app.state.workers
    workers.resumes.submit(resume, workers, claim_id)
    return {"status": "accepted"}
