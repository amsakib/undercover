"""The time, as the records store it, and how long the agent may go quiet."""

from datetime import UTC, datetime, timedelta

QUIET = timedelta(minutes=5)


def now() -> str:
    """Return the current time in UTC as ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def moment() -> str:
    """Return the current time in UTC as ISO 8601 to the millisecond, for what takes
    less than a second."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def seconds_since(at: str) -> float:
    """The seconds gone by since a time in the records."""
    return (datetime.now(UTC) - datetime.fromisoformat(at)).total_seconds()


def heard_recently(at: str | None) -> bool:
    """Whether the agent's last word on some work, if any, is less than five
    minutes old; work gone quiet for longer counts as stopped."""
    return at is not None and datetime.now(UTC) - datetime.fromisoformat(at) < QUIET
