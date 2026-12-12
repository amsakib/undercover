"""The agent's operations: the payloads it takes, and what each one checks before it
starts its work in the background.

A payload names its operation and carries its inputs, none of them optional. Each
answers at once: that the work is accepted, or why it's refused. One dispatch,
evaluation or stretch of a round's work runs at a time, and resumed claims run
beside it.
"""

import threading
from collections.abc import Callable
from typing import Annotated, Any, Literal

from bedrock_agentcore import BedrockAgentCoreApp
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.exceptions import HTTPException

from agent import api, background, dispatcher, harness, improver


class Busy(Exception):
    """Something else is running, and only one thing does at a time."""


REFUSALS = (Busy, api.Refused, harness.CannotResume)


class OneAtATime:
    """The lock held while something is running, and what holds it."""

    def __init__(self) -> None:
        self.running = threading.Lock()
        self.holder = ""

    def take(self, holder: str) -> None:
        """Take the lock for something, or say what holds it."""
        if not self.running.acquire(blocking=False):
            raise Busy(f"{self.holder} is running")
        self.holder = holder

    def hold(self, work: Callable[[], str]) -> str:
        """Do the holder's work, then mark any run it left running as stopped and let
        the next one start."""
        try:
            return work()
        finally:
            try:
                api.stop_runs()
            finally:
                self.running.release()


going = OneAtATime()


def start_alone(app: BedrockAgentCoreApp, name: str, work: Callable[[], str]) -> None:
    """Start a piece of work in the background, or refuse while another runs."""
    going.take(name)
    background.start(app, name, lambda: going.hold(work))


def current_model_settings() -> dict[str, str]:
    """The model and effort the current version runs with, for a run to record."""
    return harness.model_settings(api.current_version())


class Payload(BaseModel):
    """A payload, with exactly its operation's inputs."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Health(Payload):
    """Check that the agent is ready to work."""

    operation: Literal["health"]


class StartDispatch(Payload):
    """Start a dispatch with N claim agents at once."""

    operation: Literal["start_dispatch"]
    concurrency: int = Field(ge=1)

    def start(self, app: BedrockAgentCoreApp) -> None:
        def work() -> str:
            settings = current_model_settings()
            run = api.create_dispatch({"concurrency": self.concurrency, **settings})
            return dispatcher.dispatch(run)["status"]

        start_alone(app, "A dispatch", work)


class StartEvaluation(Payload):
    """Start an evaluation of a labelled set, or its tiny claims, with N claim agents
    at once."""

    operation: Literal["start_evaluation"]
    concurrency: int = Field(ge=1)
    eval_set: str
    tiny: bool

    def start(self, app: BedrockAgentCoreApp) -> None:
        def work() -> str:
            asked = self.model_dump(exclude={"operation"})
            run = api.create_evaluation({**asked, **current_model_settings()})
            return dispatcher.dispatch(run)["status"]

        start_alone(app, "An evaluation", work)


class StartRound(Payload):
    """Start a round of improvement for a handler."""

    operation: Literal["start_round"]
    handler_id: str

    def start(self, app: BedrockAgentCoreApp) -> None:
        start_alone(
            app,
            "A round of improvement",
            lambda: improver.start_round(self.handler_id),
        )


class DecideProposal(Payload):
    """Record a handler's decision on a round's proposal and carry the round on."""

    operation: Literal["decide_proposal"]
    round_id: int
    decision: Literal["approve", "reject"]
    reason: str
    handler_id: str

    def start(self, app: BedrockAgentCoreApp) -> None:
        name = f"Round {self.round_id}"
        going.take(name)
        try:
            improver.record_decision(
                self.round_id, self.decision, self.reason, self.handler_id
            )
        except Exception:
            going.running.release()
            raise

        def work() -> str:
            return improver.resume(self.round_id, self.decision, self.reason)

        background.start(app, name, lambda: going.hold(work))


class ResumeClaim(Payload):
    """Resume a paused claim with the handler's answer, beside anything else."""

    operation: Literal["resume_claim"]
    claim_id: str

    def start(self, app: BedrockAgentCoreApp) -> None:
        paused = harness.paused_work(self.claim_id)

        def work() -> str:
            try:
                return harness.resume(paused)
            except harness.PASSED_ON as error:
                return f"it stays in progress: {error}"

        background.start(app, f"Resuming {self.claim_id}", work)


Work = StartDispatch | StartEvaluation | StartRound | DecideProposal | ResumeClaim
PAYLOAD: TypeAdapter[Health | Work] = TypeAdapter(
    Annotated[Health | Work, Field(discriminator="operation")]
)


def what_is_wrong(error: ValidationError) -> str:
    """What's wrong with a payload, naming each input at fault."""
    return "; ".join(
        ": ".join([*(str(part) for part in found["loc"]), found["msg"]])
        for found in error.errors()
    )


def answer(app: BedrockAgentCoreApp, payload: Any) -> dict[str, Any]:
    """Start what a payload asks for and say it's accepted, or why it's refused; a
    400 when the payload is wrong."""
    try:
        asked = PAYLOAD.validate_python(payload)
    except ValidationError as error:
        raise HTTPException(400, what_is_wrong(error)) from error
    if isinstance(asked, Health):
        return {"healthy": True}
    try:
        asked.start(app)
    except REFUSALS as reason:
        return {"refused": str(reason)}
    return {"accepted": True}
