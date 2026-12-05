"""The bodies the API accepts."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Step(BaseModel):
    kind: Literal["tool_call", "tool_result", "message", "read", "error"]
    text: str


class ClaimStart(BaseModel):
    thread_id: str = Field(min_length=1)


class Release(BaseModel):
    reason: str


class Decision(BaseModel):
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(ge=0)
    reasons: str
    policy_section: str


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

Concurrency = Annotated[int, Field(ge=1, le=MAX_CONCURRENCY)]


class DispatchStart(BaseModel):
    concurrency: Concurrency


class DispatchCreate(BaseModel):
    concurrency: Concurrency
    model: str
    reasoning_effort: str


EvalSet = Literal["evaluation", "held_out"]


class EvaluationStart(BaseModel):
    concurrency: Concurrency
    eval_set: EvalSet
    tiny: bool


class EvaluationCreate(EvaluationStart):
    model: str
    reasoning_effort: str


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
