"""What changed between two texts, line by line, with Python's difflib."""

from difflib import SequenceMatcher

CONTEXT = 3


def unchanged(lines: list[str], first: bool, last: bool) -> list[dict[str, str]]:
    """A run of unchanged lines, folded down to a few lines of context on each
    side of a change."""
    after_change = 0 if first else CONTEXT
    before_change = 0 if last else CONTEXT
    if len(lines) <= after_change + before_change + 1:
        return [{"kind": "same", "text": line} for line in lines]
    folded = len(lines) - after_change - before_change
    return [
        *({"kind": "same", "text": line} for line in lines[:after_change]),
        {"kind": "folded", "text": f"{folded} unchanged lines"},
        *(
            {"kind": "same", "text": line}
            for line in lines[len(lines) - before_change :]
        ),
    ]


def diff(old: str, new: str) -> list[dict[str, str]]:
    """Each line of the new text as same, added or removed against the old, with
    long unchanged runs folded."""
    before, after = old.splitlines(), new.splitlines()
    codes = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    lines: list[dict[str, str]] = []
    for i, (tag, i1, i2, j1, j2) in enumerate(codes):
        if tag == "equal":
            lines += unchanged(before[i1:i2], i == 0, i == len(codes) - 1)
            continue
        lines += [{"kind": "removed", "text": line} for line in before[i1:i2]]
        lines += [{"kind": "added", "text": line} for line in after[j1:j2]]
    return lines
