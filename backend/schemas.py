"""The bodies the API accepts."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints


class Step(BaseModel):
    kind: Literal[
        "check",
        "tool_call",
        "tool_result",
        "message",
        "lookup",
        "memory_search",
        "memory_save",
        "refusal",
        "error",
    ]
    text: str
    detail: dict[str, Any] | None


class ClaimStart(BaseModel):
    thread_id: str = Field(min_length=1)


class Release(BaseModel):
    reason: str


class Decision(BaseModel):
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(ge=0)
    section: str
    reason: str
    decided_by: str


class Hold(BaseModel):
    reason: str = Field(min_length=1)


class SendBack(BaseModel):
    note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class Take(BaseModel):
    taken_by: Literal["resume", "dispatch"]


class Payment(BaseModel):
    amount: float = Field(gt=0)


class ModelCall(BaseModel):
    run_id: int | None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


class WorkPeriod(BaseModel):
    run_id: int | None
    started_at: datetime
    finished_at: datetime


MAX_CONCURRENCY = 25
DEFAULT_CONCURRENCY = 3
DEFAULT_MAX_CLAIMS = 5

Concurrency = Annotated[int, Field(ge=1, le=MAX_CONCURRENCY)]


class DispatchStart(BaseModel):
    concurrency: Concurrency
    max_claims: Annotated[int, Field(ge=1)] | None


EvalSet = Literal["evaluation", "held_out"]


class EvaluationStart(BaseModel):
    concurrency: Concurrency
    eval_set: EvalSet
    tiny: bool


class Failure(BaseModel):
    reason: str


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    description: str
    amount: float = Field(ge=0)
    quantity: int = Field(ge=1)
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ]
    nights: int = Field(ge=0)
    hours: float = Field(ge=0)


class PayoutRequest(BaseModel):
    benefit: Benefit
    lines: list[Line]
    paid_by_others: float = Field(ge=0)


class Objectives(BaseModel):
    accuracy: float = Field(ge=0, le=1)
    grade: float = Field(ge=0, le=3)


class Margins(Objectives):
    cost_per_claim: float = Field(ge=0, le=10)
    seconds_per_claim: float = Field(ge=0, le=10)


class PlatformSettings(BaseModel):
    approval_limit: float = Field(gt=0)
    objectives: Objectives
    noise: Margins
    tolerance: Margins
    spending_limit: float = Field(gt=0)
    agents_at_once: Concurrency


class RoundStage(BaseModel):
    stage: Literal[
        "first_evaluations",
        "improver_working",
        "evaluating",
        "verdict",
    ]
    progress: int = Field(ge=0, le=3)


class ChangeProposal(BaseModel):
    kind: Literal["change"]
    instructions: str = Field(min_length=1)
    model: str
    reasoning_effort: str
    reason: str


class RecipeProposal(BaseModel):
    kind: Literal["recipe"]
    recipe: str = Field(min_length=1)
    reason: str


Proposal = Annotated[ChangeProposal | RecipeProposal, Field(discriminator="kind")]


class Rejection(BaseModel):
    reason: str = Field(min_length=1)


class NewVersion(BaseModel):
    instructions: str = Field(min_length=1)
    model: str
    reasoning_effort: str
    reason: str


class NewRecipe(BaseModel):
    recipe: str = Field(min_length=1)
    reason: str


class RoundEvaluation(BaseModel):
    eval_set: EvalSet
    version: int


class RoundModelCall(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


class Message(BaseModel):
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


class ConfirmationAnswer(BaseModel):
    step_id: int
    confirmed: bool


class TurnStep(BaseModel):
    tool: str = Field(min_length=1)
    kind: Literal["claims", "customers", "work", "context", "memory", "action"]
    input: str
    arguments: dict[str, Any]


class TurnStepEnd(BaseModel):
    status: Literal["done", "refused", "failed"]
    result: str
    detail: dict[str, Any] | None


class Spent(BaseModel):
    model_calls: int = Field(ge=0)
    cost: float = Field(ge=0)


class TurnAnswer(Spent):
    answer: str


class TurnFailure(Spent):
    reason: str = Field(min_length=1)


class SignOffCard(BaseModel):
    claim_id: str
    customer: str
    amount: float
    reason: str


class TurnPause(Spent):
    step_id: int
    card: SignOffCard
