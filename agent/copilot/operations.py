"""The Copilot's operations: the payloads it takes, and what each checks before its
work starts in the background.

A turn and an answer to a confirmation both start by asking the app who is signed in.
If the app doesn't accept the sign-in, it ends there, before any call to the model.
"""

from typing import Annotated, Any, Literal

from bedrock_agentcore import BedrockAgentCoreApp
from pydantic import Field, SecretStr, TypeAdapter

from agent import background
from agent.api import Refused
from agent.copilot import turns
from agent.payloads import Health, Payload, read


class TurnPayload(Payload):
    """The turn to work on, and the sign-in of the handler whose turn it is."""

    conversation_id: str
    turn_id: int
    sign_in: SecretStr

    def ready(self) -> turns.Turn:
        """The turn, ready to run, or api.Refused when the app doesn't accept the
        sign-in."""
        return turns.prepare(self.sign_in, self.conversation_id, self.turn_id)


class WorkTurn(TurnPayload):
    """Work a turn on a handler's message."""

    operation: Literal["work_turn"]
    message: str

    def start(self, app: BedrockAgentCoreApp) -> None:
        turn = self.ready()
        background.start(
            app,
            f"Turn {self.turn_id}",
            lambda: turns.work(turn, self.message),
        )


class AnswerConfirmation(TurnPayload):
    """Carry a turn on with the handler's answer to its confirmation."""

    operation: Literal["answer_confirmation"]
    confirmed: bool

    def start(self, app: BedrockAgentCoreApp) -> None:
        turn = self.ready()
        background.start(
            app,
            f"Turn {self.turn_id} after its confirmation",
            lambda: turns.carry_on(turn, self.confirmed),
        )


Work = WorkTurn | AnswerConfirmation
PAYLOAD: TypeAdapter[Health | Work] = TypeAdapter(
    Annotated[Health | Work, Field(discriminator="operation")]
)


def answer(app: BedrockAgentCoreApp, payload: Any) -> dict[str, Any]:
    """Start what a payload asks for and say it's accepted, or why it's refused; a
    400 when the payload is wrong."""
    asked = read(PAYLOAD, payload)
    if isinstance(asked, Health):
        return {"healthy": True}
    try:
        asked.start(app)
    except Refused as refusal:
        return {"refused": refusal.reason}
    return {"accepted": True}
