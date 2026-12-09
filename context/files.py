"""Data governance's files, read once when the context layer starts: each YAML
file with its source, and the policy wording and the claims manual split into
their numbered sections, with their front matter kept apart."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

FOLDER = Path(__file__).parent
SECTION = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Section:
    """One numbered section of a document."""

    document: str
    number: int
    title: str
    text: str


@dataclass(frozen=True)
class DataFile:
    """A YAML file and its source."""

    file: str
    source: dict[str, str]
    data: dict[str, Any]


@dataclass(frozen=True)
class Document:
    """A document's file, its front matter's source and version, and its
    sections."""

    file: str
    source: dict[str, str]
    version: str
    sections: dict[int, Section]


def read_yaml(name: str) -> DataFile:
    """One YAML file, with its source at the top."""
    file = f"{name}.yaml"
    data = yaml.safe_load((FOLDER / file).read_text(encoding="utf-8"))
    return DataFile(file=file, source=data["source"], data=data)


def split(document: str, text: str) -> tuple[dict[str, Any], list[Section]]:
    """A document's front matter and its numbered sections."""
    _, front, body = text.split("---\n", 2)
    headings = list(SECTION.finditer(body))
    ends = [h.start() for h in headings[1:]] + [len(body)]
    sections = [
        Section(document, int(h.group(1)), h.group(2), body[h.end() : end].strip())
        for h, end in zip(headings, ends, strict=True)
    ]
    return yaml.safe_load(front), sections


def read_document(document: str) -> Document:
    """One document from its markdown file."""
    file = f"{document}.md"
    front, sections = split(document, (FOLDER / file).read_text(encoding="utf-8"))
    return Document(
        file=file,
        source=front["source"],
        version=front["version"],
        sections={s.number: s for s in sections},
    )


GLOSSARY = read_yaml("glossary")
DATA_DICTIONARY = read_yaml("data_dictionary")
PLANS = read_yaml("plans")
CLAIM_RULES = read_yaml("claim_rules")
REFERENCE_DATA = read_yaml("reference_data")
DOCUMENTS = {name: read_document(name) for name in ("policy_wording", "claims_manual")}
