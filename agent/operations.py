"""The agent's operations: the payloads it takes, and what each one checks before it
starts its work in the background.

A payload names its operation and carries its inputs, none of them optional. Each
answers at once: that the work is accepted, or why it's refused. The app decides what
may go at once, and creates each run and round before it asks for it to be worked.
"""

from typing import Annotated, Any, Literal

from bedrock_agentcore import BedrockAgentCoreApp
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.exceptions import HTTPException

from agent import api, background, dispatcher, harness, improver, improver_api


class CannotWork(Exception):
    """A run or a round isn't there to be worked any more."""


REFUSALS = (CannotWork, api.Refused, harness.CannotResume)


class Payload(BaseModel):
    """A payload, with exactly its operation's inputs."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Health(Payload):
    """Check that the agent is ready to work."""

    operation: Literal["health"]


class WorkRun(Payload):
    """Work a run the app has created: a dispatch or an evaluation."""

    operation: Literal["work_run"]
    run_id: int

    def start(self, app: BedrockAgentCoreApp) -> None:
        run = api.run(self.run_id)
        if run["status"] != "running":
            raise CannotWork(f"Run {self.run_id} is {run['status']}")
        background.start(
            app,
            f"Run {self.run_id}",
            lambda: dispatcher.dispatch(run)["status"],
            lambda: api.record_run_heartbeat(self.run_id),
        )


def open_round(round_id: int) -> dict[str, Any]:
    """A round that is open, or CannotWork."""
    found = improver_api.round_record(round_id)
    if found["finished_at"]:
        raise CannotWork(f"Round {round_id} is {found['stage']}")
    return found


class WorkRound(Payload):
    """Work a round the app has created, from its start."""

    operation: Literal["work_round"]
    round_id: int

    def start(self, app: BedrockAgentCoreApp) -> None:
        found = open_round(self.round_id)
        background.start(
            app,
            f"Round {self.round_id}",
            lambda: improver.work_round(found),
            lambda: improver_api.record_heartbeat(self.round_id),
        )


class CarryRoundOn(Payload):
    """Carry a round on after a handler's review of a proposal, read from the round's
    record."""

    operation: Literal["carry_round_on"]
    round_id: int
    proposal_id: int

    def start(self, app: BedrockAgentCoreApp) -> None:
        found = open_round(self.round_id)
        reviews = {d["decision_id"]: d for d in found["decisions"]}
        review = reviews.get(self.proposal_id)
        if review is None:
            raise CannotWork(
                f"Round {self.round_id} has no review of proposal {self.proposal_id}"
            )
        background.start(
            app,
            f"Round {self.round_id}",
            lambda: improver.carry_round_on(found, review),
            lambda: improver_api.record_heartbeat(self.round_id),
        )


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

        background.start(
            app,
            f"Resuming {self.claim_id}",
            work,
            lambda: api.record_claim_heartbeat(self.claim_id),
        )


Work = WorkRun | WorkRound | CarryRoundOn | ResumeClaim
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
