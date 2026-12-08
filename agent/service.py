"""The UnderCover Agent's service: starts dispatches, evaluations and rounds of
improvement, carries a round on with a handler's decision, and picks claims back
up after a sign-off.

`npm run dev` starts it on port 8002 beside the backend and the dashboard. The
backend calls it to start work, which it does in the background on a worker of
its own, one thing at a time: a dispatch, an evaluation, or a stretch of a
round's work, whose evaluations are part of it. A refusal says what is running.
A sign-off is worked on a second worker, so it is paid within seconds even during
a dispatch. On startup it marks any run or round left working as stopped, and
carries on with any claim signed off while it was down; a round waiting for a
handler stays waiting, to carry on from its saved progress.
"""

import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agent import api, connections, dispatcher, harness, improver

BACKEND_WAIT_SECONDS = 30

logger = logging.getLogger("uvicorn.error")


@dataclass
class Workers:
    """The service's two workers, the lock held while something is running and
    what holds it, and the claims being resumed after a sign-off, which a
    dispatch skips."""

    runs: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1))
    resumes: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(1))
    running: threading.Lock = field(default_factory=threading.Lock)
    holder: str = ""
    resuming: set[str] = field(default_factory=set)


class DispatchStart(BaseModel):
    concurrency: int = Field(ge=1)


class EvaluationStart(DispatchStart):
    eval_set: str
    tiny: bool


class RoundStart(BaseModel):
    handler_id: str


class ProposalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str
    handler_id: str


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
    """Once the backend answers, mark any run or round left working as stopped and
    carry on with the claims signed off while the service was down."""
    for _ in range(BACKEND_WAIT_SECONDS):
        if api.backend_up():
            break
        time.sleep(1)
    api.stop_runs()
    improver.stop_working_rounds()
    for claim in harness.signed_off():
        resume(workers, claim["claim_id"])


def take(workers: Workers, holder: str) -> None:
    """Take the one-at-a-time lock for something, or refuse, saying what holds it."""
    if not workers.running.acquire(blocking=False):
        raise HTTPException(409, f"{workers.holder} is running")
    workers.holder = holder


def hold(workers: Workers, work: Callable[[], Any]) -> None:
    """Do a piece of work holding the lock, then let the next one start.

    Work that ends with an error is logged, and any run left running is marked as
    stopped.
    """
    try:
        work()
        logger.info("%s finished", workers.holder)
    except Exception:
        logger.exception("%s stopped with an error", workers.holder)
    finally:
        api.stop_runs()
        workers.running.release()


def begin(workers: Workers, holder: str, work: Callable[[], Any]) -> None:
    """Start a piece of work in the background, or refuse while another runs."""
    take(workers, holder)
    workers.runs.submit(hold, workers, work)


def work_run(workers: Workers, create: Callable[[], dict[str, Any]]) -> None:
    """Create a run through the backend and work it."""
    run = create()
    dispatcher.dispatch(run, set(workers.resuming))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the workers with the checkpointer open, so a sign-off is picked up at
    once, and let them finish what they are on at shutdown. Without the agent's key
    the backend refuses every call, so the service doesn't start."""
    if not os.getenv("UNDERCOVER_API_KEY"):
        raise RuntimeError("UNDERCOVER_API_KEY is missing")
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
    """Start a dispatch with N claim agents at once; refused while something runs."""
    workers = request.app.state.workers

    def create() -> dict[str, Any]:
        return api.create_dispatch(
            {"concurrency": start.concurrency, **current_model_settings()}
        )

    begin(workers, "A dispatch", lambda: work_run(workers, create))
    return {"status": "accepted"}


@app.post("/evaluations", status_code=202, operation_id="start_evaluation")
def start_evaluation(start: EvaluationStart, request: Request) -> dict[str, str]:
    """Start an evaluation of a labelled set with N claim agents at once; refused
    while something runs."""
    workers = request.app.state.workers

    def create() -> dict[str, Any]:
        return api.create_evaluation({**start.model_dump(), **current_model_settings()})

    begin(workers, "An evaluation", lambda: work_run(workers, create))
    return {"status": "accepted"}


@app.post("/rounds", status_code=202, operation_id="start_round")
def start_round(start: RoundStart, request: Request) -> dict[str, str]:
    """Start a round of improvement for a handler; refused while something runs."""
    begin(
        request.app.state.workers,
        "A round of improvement",
        lambda: improver.start_round(start.handler_id),
    )
    return {"status": "accepted"}


@app.post(
    "/rounds/{round_id}/decisions", status_code=202, operation_id="decide_proposal"
)
def decide_proposal(
    round_id: int, decision: ProposalDecision, request: Request
) -> dict[str, str]:
    """Record a handler's decision on a round's proposal and carry the round on;
    refused while something runs."""
    workers = request.app.state.workers
    take(workers, f"Round {round_id}")
    try:
        improver.record_decision(
            round_id, decision.decision, decision.reason, decision.handler_id
        )
    except api.Refused as refusal:
        workers.running.release()
        raise HTTPException(409, str(refusal)) from refusal
    workers.runs.submit(
        hold,
        workers,
        lambda: improver.resume(round_id, decision.decision, decision.reason),
    )
    return {"status": "accepted"}


@app.post("/claims/{claim_id}/resume", status_code=202, operation_id="resume_claim")
def resume_claim(claim_id: str, request: Request) -> dict[str, str]:
    """Pick a signed-off or stopped claim back up, in the background."""
    workers = request.app.state.workers
    workers.resumes.submit(resume, workers, claim_id)
    return {"status": "accepted"}
