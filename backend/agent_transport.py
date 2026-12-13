"""How a payload reaches the UnderCover Agent or the Copilot, and what became of it.

With an agent's runtime setting holding the ARN of its runtime, a payload goes to
AgentCore Runtime, signed with the app's own identity on AWS. Otherwise it's posted to
the agent's address. The claim agent gets its key and a new session for each payload.
The Copilot never gets the key, and its session is the conversation's. The agent took
the work, or it didn't, or an answer that never came leaves it unknown.
"""

import json
import os
import time
from dataclasses import dataclass
from functools import cache
from typing import Any
from uuid import uuid4

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, HTTPClientError

TIMEOUT_SECONDS = 10
RUNTIME_CONFIG = Config(
    connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 1}
)
NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol)
CONFLICT = "RetryableConflictException"


@dataclass(frozen=True)
class Agent:
    """Where one of our agents is reached: the settings for its address and its
    runtime, and the waits before a payload is sent again when Runtime says it's
    starting or stopping the session."""

    url_setting: str
    default_url: str
    runtime_setting: str
    conflict_waits: tuple[float, ...]


CLAIM_AGENT = Agent(
    "UNDERCOVER_AGENT", "http://127.0.0.1:8080", "UNDERCOVER_AGENT_RUNTIME", ()
)
COPILOT = Agent(
    "UNDERCOVER_COPILOT",
    "http://127.0.0.1:8081",
    "UNDERCOVER_COPILOT_RUNTIME",
    (0.5, 1.0, 2.0),
)


class NotAccepted(Exception):
    """The agent didn't say that it accepted the work."""


class NotTaken(NotAccepted):
    """The agent didn't take the work."""


class Refused(NotTaken):
    """The agent refused the work, with its reason."""


class Unreachable(NotTaken):
    """The payload never reached the agent."""


class AgentError(NotTaken):
    """The agent, or AWS on its behalf, answered with an error."""


class Unknown(NotAccepted):
    """The payload was sent, but no answer says whether the agent took the work."""


class Conflict(AgentError):
    """Runtime was starting or stopping the session, so the payload never reached the
    agent and is safe to send again."""


def send(payload: dict[str, Any]) -> None:
    """Send the claim agent a payload, in a session of its own, returning once it has
    accepted the work."""
    key = os.getenv("UNDERCOVER_API_KEY", "")
    headers = {"Authorization": f"Bearer {key}"}
    deliver(CLAIM_AGENT, payload, headers, str(uuid4()))


def send_to_copilot(payload: dict[str, Any], conversation_id: str) -> None:
    """Send the Copilot a payload, in its conversation's session, returning once it has
    accepted the work."""
    deliver(COPILOT, payload, {}, conversation_id)


def deliver(
    agent: Agent, payload: dict[str, Any], headers: dict[str, str], session: str
) -> None:
    """Send an agent a payload by its route, and raise what became of it unless the
    agent accepted the work."""
    runtime = os.getenv(agent.runtime_setting)
    if runtime:
        answer = invoke_past_conflicts(agent, runtime, payload, session)
    else:
        url = os.getenv(agent.url_setting) or agent.default_url
        answer = post(url, payload, headers)
    if not isinstance(answer, dict):
        raise Unknown(f"The agent answered {answer!r}")
    if "refused" in answer:
        raise Refused(answer["refused"])
    if not answer.get("accepted"):
        raise Unknown(f"The agent answered {answer!r}")


def post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
    """Post a payload to the agent at an address and return its answer."""
    try:
        response = httpx.post(
            f"{url}/invocations",
            json=payload,
            headers=headers,
            timeout=TIMEOUT_SECONDS,
        )
    except NEVER_SENT as error:
        raise Unreachable(str(error)) from error
    except httpx.HTTPError as error:
        raise Unknown(str(error)) from error
    if response.is_error:
        raise AgentError(agents_error(response))
    return read(response.content)


def agents_error(response: httpx.Response) -> str:
    """The error in the agent's answer, or the answer's status when it has none."""
    try:
        return response.json()["error"]
    except (ValueError, KeyError, TypeError):
        return f"{response.status_code} {response.reason_phrase}"


@cache
def runtime_client() -> Any:
    """The client for AgentCore Runtime, in the region the app runs in. It makes one
    attempt at each call, since a retry could start the same work twice."""
    session = boto3.Session(region_name=os.getenv("AWS_REGION"))
    return session.client("bedrock-agentcore", config=RUNTIME_CONFIG)


def invoke_past_conflicts(
    agent: Agent, runtime: str, payload: dict[str, Any], session: str
) -> Any:
    """Send a payload to an agent's runtime and return its answer, sending it again
    after each of the agent's waits when Runtime answers with a conflict. No other
    failure is tried again, since the agent may have started the work."""
    for wait in agent.conflict_waits:
        try:
            return invoke(runtime, payload, session)
        except Conflict:
            time.sleep(wait)
    return invoke(runtime, payload, session)


def invoke(runtime: str, payload: dict[str, Any], session: str) -> Any:
    """Send a payload to a runtime in a session and return its answer."""
    try:
        response = runtime_client().invoke_agent_runtime(
            agentRuntimeArn=runtime,
            runtimeSessionId=session,
            contentType="application/json",
            accept="application/json",
            payload=json.dumps(payload).encode(),
        )
    except ClientError as error:
        found = error.response["Error"]
        failure = Conflict if found["Code"] == CONFLICT else AgentError
        raise failure(found["Message"]) from error
    except HTTPClientError as error:
        raise Unknown(str(error)) from error
    except BotoCoreError as error:
        raise Unreachable(str(error)) from error
    try:
        content = response["response"].read()
    except Exception as error:
        raise Unknown(str(error)) from error
    return read(content)


def read(content: bytes) -> Any:
    """The JSON in an answer."""
    try:
        return json.loads(content)
    except ValueError as error:
        raise Unknown(f"The agent's answer can't be read: {error}") from error
