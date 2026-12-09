"""The policy wording and the claims manual in the database, from the context
layer's files: each split into its numbered sections with the version in its
front matter, their contents for the claim agent's instructions, and the claims
manual's version in force."""

import re
from typing import Any

import yaml
from sqlalchemy import Connection, insert, select

from backend.tables import documents, sections

SECTION = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
NAMES = {"policy_wording": "policy wording", "claims_manual": "claims manual"}


def split(text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A document's front matter and its numbered sections."""
    _, front, body = text.split("---\n", 2)
    headings = list(SECTION.finditer(body))
    ends = [h.start() for h in headings[1:]] + [len(body)]
    found = [
        {
            "number": int(h.group(1)),
            "title": h.group(2),
            "text": body[h.end() : end].strip(),
        }
        for h, end in zip(headings, ends, strict=True)
    ]
    return yaml.safe_load(front), found


def seed_document(conn: Connection, document: str, text: str) -> None:
    """Store a document's version and its sections."""
    front, found = split(text)
    conn.execute(insert(documents).values(document=document, version=front["version"]))
    conn.execute(insert(sections), [{"document": document, **s} for s in found])


def contents(conn: Connection) -> str:
    """Each document's sections by number and title, which end the claim agent's
    instructions."""
    parts = []
    for document, name in NAMES.items():
        version = conn.scalar(
            select(documents.c.version).where(documents.c.document == document)
        )
        rows = conn.execute(
            select(sections.c.number, sections.c.title)
            .where(sections.c.document == document)
            .order_by(sections.c.number)
        )
        listed = "\n".join(f"- {row.number}. {row.title}" for row in rows)
        parts.append(
            f"## The {name}'s sections\n\n`{document}`, version {version}:\n\n{listed}"
        )
    return "\n\n".join(parts)


def manual_version(conn: Connection) -> str:
    """The version of the claims manual in force."""
    return conn.execute(
        select(documents.c.version).where(documents.c.document == "claims_manual")
    ).scalar_one()
