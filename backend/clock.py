"""The time, as the records store it."""

from datetime import UTC, datetime


def now() -> str:
    """Return the current time in UTC as ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")
