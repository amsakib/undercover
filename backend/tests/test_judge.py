"""The judge: Jev's grade on each explanation, against the handler's reason."""

import time

import pytest
from sqlalchemy import func, select

from backend import judge
from backend.db import engine
from backend.tables import answer_key
from backend.tests.judging import response
from backend.tests.test_evaluations import evaluation
from backend.tests.test_write import decide

HANDLER = {"decision": "decline", "reason": "Not covered.", "reference": "Section 9"}
AGENT = {"decision": "decline", "reason": "Excluded.", "section": "Section 9"}
REAL_ASK = judge.ask


@pytest.fixture
def graded(monkeypatch, jev):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    return jev


def finished(client, decided=True):
    run = evaluation(client)
    if decided:
        for c in run["claims"]:
            decide(client, c["claim_id"], "decline", 0)
    client.post(f"/api/runs/{run['run_id']}/finish")
    return client.get(f"/api/evaluations/{run['run_id']}").json()


def test_the_letter_is_the_most_likely_grade_not_the_score_rounded(graded):
    result = judge.grade(HANDLER, AGENT)
    assert result == {
        "score": 1.85,
        "letter": "B",
        "same_grounds": 0.8,
        "same_section": 0.3,
        "cost": 0.0004,
    }
    assert graded.asked == [{"handler": HANDLER, "agent": AGENT}]


def test_an_undecided_claim_is_an_f_without_asking(graded):
    assert judge.grade(HANDLER, None) == judge.UNDECIDED
    assert judge.UNDECIDED["letter"] == "F"
    assert graded.asked == []


def test_a_claim_the_judge_cant_grade_is_left_out(client, graded):
    graded.answer = TimeoutError("timed out")
    scored = finished(client)
    assert all(c["grade"] is None for c in scored["claims"])
    assert scored["measures"]["grade"] is None
    assert scored["measures"]["judge_cost"] == 0.0


def test_the_average_is_over_the_graded_claims(client, graded):
    scored = finished(client)
    assert [c["grade"]["letter"] for c in scored["claims"]] == ["B"] * 5
    assert scored["measures"]["grade"] == pytest.approx(1.85)
    assert scored["measures"]["judge_cost"] == pytest.approx(0.002)
    assert scored["measures"]["cost_per_claim"] == 0.0
    sent = graded.asked[0]
    assert set(sent["handler"]) == {"decision", "reason", "reference"}
    assert sent["agent"] == {
        "decision": "decline",
        "reason": "The delay is covered.",
        "section": "Section 3. Trip Delay",
    }


def test_ask_goes_to_judge_url_once_within_ten_seconds(monkeypatch):
    calls = []

    class Client:
        def __init__(self, api_key):
            self.alpha = self
            self.decisions = self

        def create(self, **kwargs):
            calls.append(kwargs)
            return response()

    monkeypatch.setattr(judge, "OpenRouter", Client)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("JUDGE_URL", "http://127.0.0.1:8005")
    REAL_ASK({"handler": HANDLER, "agent": AGENT})
    [call] = calls
    assert call["server_url"] == "http://127.0.0.1:8005"
    assert call["timeout_ms"] == 10_000
    assert call["retries"].strategy == "none"
    assert call["model"] == "typesafe/jev-1.13"
    monkeypatch.delenv("JUDGE_URL")
    assert judge.judge_url() == "https://openrouter.ai"


def test_grading_a_whole_set_takes_about_one_calls_time(client, graded, monkeypatch):
    def slow(state):
        time.sleep(1)
        return response()

    monkeypatch.setattr(judge, "ask", slow)
    run = client.post(
        "/api/evaluations",
        json={
            "concurrency": 3,
            "model": "m",
            "reasoning_effort": "low",
            "eval_set": "held_out",
            "tiny": False,
        },
    ).json()
    for c in run["claims"]:
        decide(client, c["claim_id"], "decline", 0)
    started = time.monotonic()
    client.post(f"/api/runs/{run['run_id']}/finish")
    assert time.monotonic() - started < 3
    scored = client.get(f"/api/evaluations/{run['run_id']}").json()
    assert len([c for c in scored["claims"] if c["grade"]]) == 25


def test_a_free_model_is_still_graded(client, graded, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    finished(client)
    assert len(graded.asked) == 5


def test_without_an_openrouter_key_nothing_is_graded(client, jev):
    scored = finished(client)
    assert jev.asked == []
    assert scored["measures"]["grade"] is None


def test_seeding_stores_a_reference_for_every_label(client):
    client.get("/api/health")
    with engine().connect() as conn:
        missing = conn.scalar(
            select(func.count())
            .select_from(answer_key)
            .where((answer_key.c.reference.is_(None)) | (answer_key.c.reference == ""))
        )
        total = conn.scalar(select(func.count()).select_from(answer_key))
    assert (missing, total) == (0, 50)
