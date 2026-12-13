"""What every agent's payloads share: their checks, the health check, and what a
caller is told when a payload is wrong."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from starlette.exceptions import HTTPException


class Payload(BaseModel):
    """A payload, with exactly its operation's inputs."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Health(Payload):
    """Check that the agent is ready to work."""

    operation: Literal["health"]


def what_is_wrong(error: ValidationError) -> str:
    """What's wrong with a payload, naming each input at fault and never its value."""
    return "; ".join(
        ": ".join([*(str(part) for part in found["loc"]), found["msg"]])
        for found in error.errors()
    )


def read[T](operations: TypeAdapter[T], payload: Any) -> T:
    """The operation a payload asks for, or a 400 when the payload is wrong."""
    try:
        return operations.validate_python(payload)
    except ValidationError as error:
        raise HTTPException(400, what_is_wrong(error)) from None
