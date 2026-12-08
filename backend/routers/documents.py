"""The policy wording and the claims manual, by section."""

from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from backend.auth import AgentOrHandler
from backend.db import DB
from backend.tables import documents, sections

EXCERPT = 200

router = APIRouter(prefix="/api/documents", dependencies=[AgentOrHandler])


@router.get("/search", operation_id="search_documents")
def search_documents(query: str, conn: DB) -> list[dict[str, str]]:
    """Find the sections of the wording and the manual holding every query word."""
    words = query.lower().split()
    rows = conn.execute(
        select(
            sections.c.document, sections.c.section, sections.c.title, sections.c.text
        ).order_by(sections.c.document.desc(), sections.c.position)
    )
    found = []
    for row in rows:
        text = row.text.lower()
        if words and all(w in text or w in row.title.lower() for w in words):
            start = max(text.find(words[0]) - EXCERPT // 2, 0)
            found.append(
                {
                    "document": row.document,
                    "section": row.section,
                    "title": row.title,
                    "excerpt": row.text[start : start + EXCERPT],
                }
            )
    return found


@router.get("/{document}", operation_id="get_contents")
def get_contents(document: str, conn: DB) -> dict[str, Any]:
    """Get a document's title, introduction and list of sections."""
    row = conn.execute(
        select(documents.c.title, documents.c.intro).where(
            documents.c.document == document
        )
    ).first()
    if row is None:
        raise HTTPException(404, f"No document {document}")
    found = conn.execute(
        select(sections.c.section, sections.c.title)
        .where(sections.c.document == document)
        .order_by(sections.c.position)
    )
    return {**row._mapping, "sections": [dict(s._mapping) for s in found]}


@router.get("/{document}/sections/{section}", operation_id="get_section")
def get_section(document: str, section: str, conn: DB) -> dict[str, str]:
    """Get one section of a document."""
    row = conn.execute(
        select(
            sections.c.document, sections.c.section, sections.c.title, sections.c.text
        ).where(sections.c.document == document, sections.c.section == section)
    ).first()
    if row is None:
        raise HTTPException(404, f"No section {section} in {document}")
    return dict(row._mapping)
