"""UnderCover's tables, written once for SQLite and Postgres."""

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    Integer,
    MetaData,
    Table,
    Text,
)

metadata = MetaData()


def record(name: str, key: str) -> Table:
    """A table of JSON records from data/, by their id."""
    return Table(
        name, metadata, Column(key, Text, primary_key=True), Column("data", JSON)
    )


claims = Table(
    "claims",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("position", Integer),
    Column("status", Text),
    Column("attempts", Integer),
    Column("customer_id", Text),
    Column("thread_id", Text),
    Column("evaluation_id", Integer),
    Column("copy_of", Text),
    Column("data", JSON),
    Column("resume_heard_at", Text),
)
claim_stops = Table(
    "claim_stops",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("asked_by", Text),
    Column("asked_at", Text),
)
policies = record("policies", "policy_id")
held_out_claims = record("held_out_claims", "claim_id")
customers = record("customers", "customer_id")
plans = record("plans", "plan")
handlers = Table(
    "handlers",
    metadata,
    Column("handler_id", Text, primary_key=True),
    Column("email", Text, unique=True),
    Column("data", JSON),
)
settings = record("settings", "key")

decisions = Table(
    "decisions",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("decision", Text),
    Column("payout", Float),
    Column("calculation", JSON),
    Column("section", Text),
    Column("reason", Text),
    Column("decided_by", Text),
    Column("decided_at", Text),
    Column("manual_version", Text),
    Column("signed_off_by", Text),
    Column("signed_off_at", Text),
    Column("approval_limit", Float),
    Column("hold_reason", Text),
)
sent_back_decisions = Table(
    "sent_back_decisions",
    metadata,
    Column("sent_back_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text),
    Column("decision", JSON),
    Column("note", Text),
    Column("sent_back_by", Text),
    Column("sent_back_at", Text),
)
calculations = Table(
    "calculations",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("attempt", Integer, primary_key=True, autoincrement=False),
    Column("calculation", JSON),
    Column("payout", Float),
)
payments = Table(
    "payments",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("amount", Float),
    Column("paid_by", Text),
    Column("paid_at", Text),
    Column("signed_off_by", Text),
    Column("signed_off_at", Text),
)
steps = Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text),
    Column("kind", Text),
    Column("text", Text),
    Column("detail", JSON),
    Column("at", Text),
)
documents = Table(
    "documents",
    metadata,
    Column("document", Text, primary_key=True),
    Column("version", Text),
)
sections = Table(
    "sections",
    metadata,
    Column("document", Text, primary_key=True),
    Column("number", Integer, primary_key=True, autoincrement=False),
    Column("title", Text),
    Column("text", Text),
)
runs = Table(
    "runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("kind", Text),
    Column("concurrency", Integer),
    Column("status", Text),
    Column("eval_set", Text),
    Column("tiny", Boolean),
    Column("model", Text),
    Column("reasoning_effort", Text),
    Column("version", Integer),
    Column("round_id", Integer),
    Column("started_at", Text),
    Column("heard_at", Text),
    Column("finished_at", Text),
    Column("stop_reason", Text),
)
run_claims = Table(
    "run_claims",
    metadata,
    Column("run_id", Integer, primary_key=True),
    Column("claim_id", Text, primary_key=True),
    Column("position", Integer),
)
answer_key = Table(
    "answer_key",
    metadata,
    Column("eval_set", Text, primary_key=True),
    Column("claim_id", Text, primary_key=True),
    Column("position", Integer),
    Column("decision", Text),
    Column("payout", Float),
    Column("reason", Text),
    Column("reference", Text),
    Column("tiny", Boolean),
)
model_calls = Table(
    "model_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text),
    Column("run_id", Integer),
    Column("round_id", Integer),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("cost", Float),
    Column("at", Text),
)
work_periods = Table(
    "work_periods",
    metadata,
    Column("period_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text),
    Column("run_id", Integer),
    Column("started_at", Text),
    Column("finished_at", Text),
    Column("seconds", Float),
)
work_started = Table(
    "work_started",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("started_at", Text),
)
versions = Table(
    "versions",
    metadata,
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("instructions", Text),
    Column("model", Text),
    Column("reasoning_effort", Text),
    Column("reason", Text),
    Column("proposed_by", Text),
    Column("approved_by", Text),
    Column("approved_at", Text),
    Column("created_at", Text),
    Column("round_id", Integer),
    Column("status", Text),
)
recipes = Table(
    "recipes",
    metadata,
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("text", Text),
    Column("reason", Text),
    Column("proposed_by", Text),
    Column("approved_by", Text),
    Column("approved_at", Text),
    Column("created_at", Text),
    Column("round_id", Integer),
)
settings_changes = Table(
    "settings_changes",
    metadata,
    Column("change_id", Integer, primary_key=True, autoincrement=True),
    Column("changed_by", Text),
    Column("changed_at", Text),
    Column("before", JSON),
    Column("after", JSON),
)
grades = Table(
    "grades",
    metadata,
    Column("run_id", Integer, primary_key=True),
    Column("claim_id", Text, primary_key=True),
    Column("score", Float),
    Column("letter", Text),
    Column("same_grounds", Float),
    Column("same_section", Float),
    Column("cost", Float),
)
rounds = Table(
    "rounds",
    metadata,
    Column("round_id", Integer, primary_key=True, autoincrement=True),
    Column("thread_id", Text),
    Column("recipe_version", Integer),
    Column("settings", JSON),
    Column("stage", Text),
    Column("progress", Integer),
    Column("version_tried", Integer),
    Column("reason", Text),
    Column("before", JSON),
    Column("after", JSON),
    Column("verdict", Text),
    Column("why", Text),
    Column("proposal", JSON),
    Column("started_by", Text),
    Column("started_at", Text),
    Column("heard_at", Text),
    Column("finished_at", Text),
    Column("stop_reason", Text),
)
work_lock = Table(
    "work_lock",
    metadata,
    Column("lock_id", Integer, primary_key=True, autoincrement=False),
    Column("taken_at", Text),
)
conversations = Table(
    "conversations",
    metadata,
    Column("conversation_id", Text, primary_key=True),
    Column("handler_id", Text),
    Column("title", Text),
    Column("started_at", Text),
    Column("asked_at", Text),
)
turns = Table(
    "turns",
    metadata,
    Column("turn_id", Integer, primary_key=True, autoincrement=True),
    Column("conversation_id", Text),
    Column("message", Text),
    Column("status", Text),
    Column("started_at", Text),
    Column("working_since", Text),
    Column("seconds", Float),
    Column("answer", Text),
    Column("reason", Text),
    Column("model_calls", Integer),
    Column("cost", Float),
    Column("confirming", Integer),
    Column("card", JSON),
)
turn_steps = Table(
    "turn_steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("turn_id", Integer),
    Column("tool", Text),
    Column("kind", Text),
    Column("input", Text),
    Column("arguments", JSON),
    Column("status", Text),
    Column("result", Text),
    Column("detail", JSON),
    Column("started_at", Text),
    Column("seconds", Float),
)
round_decisions = Table(
    "round_decisions",
    metadata,
    Column("decision_id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Integer),
    Column("kind", Text),
    Column("proposal", JSON),
    Column("decision", Text),
    Column("reason", Text),
    Column("decided_by", Text),
    Column("decided_at", Text),
)
