"""The cost and time of the agent's work on each claim, recorded with its run."""

import itertools
from datetime import timedelta

from sqlalchemy import select

from agent import harness
from agent.tests.stubs import (
    COST,
    StubModel,
    approval,
    call,
    claim,
    decision,
    resume,
    sign_off,
    stub,
    work,
)
from backend.db import engine
from backend.tables import model_calls, work_periods, work_started


def rows(table, claim_id):
    with engine().connect() as conn:
        found = conn.execute(select(table).where(table.c.claim_id == claim_id))
        return [dict(row._mapping) for row in found]


def test_each_model_call_is_recorded_with_its_run():
    work("CLM-1001", stub(call("get_claim"), decision("decline", 0)), run_id=7)
    calls = rows(model_calls, "CLM-1001")
    assert [c["cost"] for c in calls] == [0.0, COST, COST]
    for recorded in calls:
        assert recorded["run_id"] == 7
        assert recorded["input_tokens"] == 1000
        assert recorded["output_tokens"] == 50


def test_calls_with_no_run_have_a_null_run():
    work("CLM-1001", stub(decision("decline", 0)))
    assert [c["run_id"] for c in rows(model_calls, "CLM-1001")] == [None, None]


def test_the_wait_for_a_sign_off_is_not_counted(monkeypatch):
    start = harness.clock()
    ticks = itertools.count()
    offset = timedelta()

    def clock():
        return start + offset + timedelta(seconds=next(ticks))

    monkeypatch.setattr(harness, "clock", clock)
    work("CLM-1001", stub(*approval(1250)), run_id=7)
    assert [p["run_id"] for p in rows(work_periods, "CLM-1001")] == [7]

    sign_off("CLM-1001")
    offset = timedelta(hours=1)
    resume("CLM-1001")
    periods = rows(work_periods, "CLM-1001")
    assert [p["run_id"] for p in periods] == [7, None]
    assert sum(p["seconds"] for p in periods) == 2
    assert claim("CLM-1001")["status"] == "decided"


def test_a_failed_attempt_keeps_its_cost_and_time():
    failing = StubModel(
        replies=itertools.chain(
            [call("get_claim")], (RuntimeError("boom") for _ in itertools.count())
        )
    )
    work("CLM-1001", failing, run_id=7)
    assert claim("CLM-1001")["status"] == "waiting"
    assert [c["run_id"] for c in rows(model_calls, "CLM-1001")] == [7, 7]
    assert [p["run_id"] for p in rows(work_periods, "CLM-1001")] == [7]


def test_a_claim_is_being_worked_only_while_its_agent_works(monkeypatch):
    seen = []
    record_step = harness.api.record_step

    def step(claim_id, *args):
        seen.append(len(rows(work_started, claim_id)))
        record_step(claim_id, *args)

    monkeypatch.setattr(harness.api, "record_step", step)
    work("CLM-1001", stub(call("get_claim"), decision("decline", 0)), run_id=7)
    assert seen
    assert set(seen) == {1}
    assert rows(work_started, "CLM-1001") == []
