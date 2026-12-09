"""The plans and the two documents, seeded from the context layer's files."""

from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from backend.db import engine
from backend.tables import documents, plans, sections, versions
from context import files

CONTEXT = Path(__file__).parent.parent.parent / "context"


def test_the_plans_are_the_context_layers(client):
    client.get("/api/health")
    expected = yaml.safe_load((CONTEXT / "plans.yaml").read_text())["plans"]
    with engine().connect() as conn:
        seeded = [row.data for row in conn.execute(select(plans))]
    assert seeded == expected


def test_the_documents_and_their_versions(client):
    client.get("/api/claims")
    with engine().connect() as conn:
        rows = conn.execute(select(documents.c.document, documents.c.version))
        found = {row.document: row.version for row in rows}
    assert found == {"policy_wording": "2026.1", "claims_manual": "2026.2"}


def test_the_backends_sections_are_the_context_layers(client):
    client.get("/api/claims")
    with engine().connect() as conn:
        rows = conn.execute(
            select(sections).order_by(sections.c.document, sections.c.number)
        )
        seeded = {(r.document, r.number): (r.title, r.text) for r in rows}
    expected = {
        (s.document, s.number): (s.title, s.text)
        for d in files.DOCUMENTS.values()
        for s in d.sections.values()
    }
    assert seeded == expected
    assert len(seeded) == 26


def test_the_agents_instructions_end_with_both_documents_contents(client):
    instructions = client.get("/api/configuration/current/agent").json()["instructions"]
    assert instructions.startswith("# UnderCover Agent")
    wording = instructions.index("## The policy wording's sections")
    manual = instructions.index("## The claims manual's sections")
    assert wording < manual
    assert "`claims_manual`, version 2026.2" in instructions
    assert instructions.endswith("- 14. Records")
    assert "- 5. Baggage and Personal Effects" in instructions[wording:manual]
    with engine().connect() as conn:
        stored = conn.execute(select(versions.c.instructions)).scalar_one()
    assert "## The claims manual's sections" not in stored


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/search?query=wild",
        "/api/documents/manual",
        "/api/documents/manual/sections/9",
        "/api/plans/economy",
    ],
)
def test_the_apps_documents_and_plans_are_gone(client, path):
    assert client.get(path).status_code == 404
