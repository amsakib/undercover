"""How a payload reaches the UnderCover Agent, and what became of it.

With UNDERCOVER_AGENT_RUNTIME set to the ARN of the agent's runtime, a payload goes
to AgentCore Runtime in a new session, signed with the app's own identity on AWS.
Otherwise it's posted to the agent at UNDERCOVER_AGENT with the agent's key. The
agent took the work, or it didn't, or an answer that never came leaves it unknown.
"""

import json
import os
from functools import cache
from typing import Any
from uuid import uuid4

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, HTTPClientError

DEFAULT_AGENT_URL = "http://127.0.0.1:8080"
TIMEOUT_SECONDS = 10
RUNTIME_CONFIG = Config(
    connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 1}
)
NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol)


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


def send(payload: dict[str, Any]) -> None:
    """Send the agent a payload, returning once it has accepted the work."""
    runtime = os.getenv("UNDERCOVER_AGENT_RUNTIME")
    answer = invoke(runtime, payload) if runtime else post(payload)
    if not isinstance(answer, dict):
        raise Unknown(f"The agent answered {answer!r}")
    if "refused" in answer:
        raise Refused(answer["refused"])
    if not answer.get("accepted"):
        raise Unknown(f"The agent answered {answer!r}")


def post(payload: dict[str, Any]) -> Any:
    """Post a payload to the agent at UNDERCOVER_AGENT and return its answer."""
    url = os.getenv("UNDERCOVER_AGENT") or DEFAULT_AGENT_URL
    key = os.getenv("UNDERCOVER_API_KEY", "")
    try:
        response = httpx.post(
            f"{url}/invocations",
            json=payload,
            headers={"Authorization": f"Bearer {key}"},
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


def invoke(runtime: str, payload: dict[str, Any]) -> Any:
    """Send a payload to the agent's runtime, in a session of its own, and return its
    answer."""
    try:
        response = runtime_client().invoke_agent_runtime(
            agentRuntimeArn=runtime,
            runtimeSessionId=str(uuid4()),
            contentType="application/json",
            accept="application/json",
            payload=json.dumps(payload).encode(),
        )
    except ClientError as error:
        raise AgentError(error.response["Error"]["Message"]) from error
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
