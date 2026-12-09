"""The claim agent's configuration in versions, and the diffs between them."""

from pathlib import Path

from sqlalchemy import insert, update

from backend.db import engine, reseed
from backend.diffs import diff
from backend.tables import recipes, versions

INSTRUCTIONS = Path(__file__).parent.parent / "instructions"


def make_current(instructions, model="google/gemini-3.5-flash-lite", effort="low"):
    """Make version 2 by hand, as a kept version from a round would be."""
    with engine().begin() as conn:
        conn.execute(update(versions).values(status="kept"))
        conn.execute(
            insert(versions).values(
                version=2,
                instructions=instructions,
                model=model,
                reasoning_effort=effort,
                reason="A test",
                proposed_by="UnderCover Improver",
                approved_by="HND-01",
                approved_at="2026-12-05T10:00:00+00:00",
                created_at="2026-12-05T10:00:00+00:00",
                round_id=1,
                status="current",
            )
        )


def test_seeding_makes_version_1_current(client):
    configuration = client.get("/api/configuration").json()
    assert configuration["current"] == 1
    [first] = configuration["versions"]
    assert first["instructions"] == (INSTRUCTIONS / "claim.md").read_text()
    assert first["model"] == "openai/gpt-6-luna"
    assert first["reasoning_effort"] == "low"
    assert first["proposed_by"] == "UnderCover"
    assert first["approved_by"] is None
    assert first["scores"]["held_out"] == {"runs": 0, "measures": None}


def test_reseeding_takes_both_back_to_version_1(client):
    make_current("New instructions")
    with engine().begin() as conn:
        conn.execute(insert(recipes).values(version=2, text="New recipe"))
    reseed()
    assert client.get("/api/configuration").json()["current"] == 1
    assert len(client.get("/api/configuration").json()["versions"]) == 1
    with engine().connect() as conn:
        texts = conn.scalars(recipes.select().with_only_columns(recipes.c.text))
        assert list(texts) == [(INSTRUCTIONS / "recipe.md").read_text()]


def test_recipe_version_1_is_the_labs():
    text = (INSTRUCTIONS / "recipe.md").read_text()
    assert text.startswith("1. Call read_results")
    assert "propose_recipe" in text


def test_the_agent_gets_its_version_and_nothing_else(client):
    agent = client.get("/api/configuration/versions/1/agent").json()
    assert set(agent) == {"version", "instructions", "model", "reasoning_effort"}
    make_current("New instructions")
    current = client.get("/api/configuration/current/agent").json()
    assert current["instructions"].startswith("New instructions\n\n## The policy")
    assert current | {"instructions": "New instructions"} == {
        "version": 2,
        "instructions": "New instructions",
        "model": "google/gemini-3.5-flash-lite",
        "reasoning_effort": "low",
    }
    assert client.get("/api/configuration/versions/9/agent").status_code == 404


def test_a_version_shows_what_it_changed(client):
    old = client.get("/api/configuration/versions/1").json()
    assert old["diff"] == []
    assert old["before"] is None
    make_current(old["instructions"] + "\nAlways refer a claim over $5,000.")
    version = client.get("/api/configuration/versions/2").json()
    assert version["before"] == {
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
    }
    assert version["approved_by_name"] == "Dana Whitfield"
    assert version["diff"][-1] == {
        "kind": "added",
        "text": "Always refer a claim over $5,000.",
    }


def test_runs_record_the_current_version(client):
    body = {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    assert client.post("/api/dispatches", json=body).json()["version"] == 1
    make_current("New instructions")
    assert client.post("/api/dispatches", json=body).json()["version"] == 2
    evaluation = client.post(
        "/api/evaluations", json={**body, "eval_set": "held_out", "tiny": True}
    ).json()
    assert evaluation["version"] == 2
    assert evaluation["round_id"] is None


def test_diff_marks_added_removed_and_unchanged_lines():
    old = "one\ntwo\nthree"
    new = "one\n2\nthree\nfour"
    assert diff(old, new) == [
        {"kind": "same", "text": "one"},
        {"kind": "removed", "text": "two"},
        {"kind": "added", "text": "2"},
        {"kind": "same", "text": "three"},
        {"kind": "added", "text": "four"},
    ]


def test_diff_folds_long_unchanged_runs():
    lines = [f"line {i}" for i in range(20)]
    new = [*lines[:10], "changed", *lines[11:]]
    found = diff("\n".join(lines), "\n".join(new))
    assert found[0] == {"kind": "folded", "text": "7 unchanged lines"}
    assert [f["text"] for f in found[1:4]] == ["line 7", "line 8", "line 9"]
    assert found[4:6] == [
        {"kind": "removed", "text": "line 10"},
        {"kind": "added", "text": "changed"},
    ]
    assert [f["text"] for f in found[6:9]] == ["line 11", "line 12", "line 13"]
    assert found[9] == {"kind": "folded", "text": "6 unchanged lines"}
    assert len(found) == 10
