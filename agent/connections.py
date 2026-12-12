"""The agent's one way to its outside services: the model on OpenRouter, the
checkpoints on Supabase, the traces in Langfuse and its identity on AWS.

Every graph in the agent, the claim agent's and the improver's, builds its model,
its checkpointer and its tracing here.
"""

import atexit
import os
from functools import cache
from typing import Any

import boto3
from langchain_core.messages import AIMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.store.base import BaseStore
from langgraph_checkpoint_aws import AgentCoreMemoryStore
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
NO_EFFORT = "default"
MODEL_TIMEOUT = 120
SCHEMA = "undercover"
POOL_SIZE = 4
POOL_TIMEOUT = 600.0
OPEN_TIMEOUT = 8.0


@cache
def rate_limiter(requests_per_minute: float) -> InMemoryRateLimiter:
    """Return the one rate limiter that every agent in this process shares."""
    return InMemoryRateLimiter(requests_per_second=requests_per_minute / 60)


def model_settings(model: str, reasoning_effort: str) -> dict[str, str]:
    """The model and reasoning effort actually used, as a run records them.

    A model named in MODEL_NAME wins, with no reasoning effort set, recorded as
    default.
    """
    name = os.getenv("MODEL_NAME")
    if name:
        return {"model": name, "reasoning_effort": NO_EFFORT}
    return {"model": model, "reasoning_effort": reasoning_effort}


def chat_model(model: str, reasoning_effort: str) -> ChatOpenAI:
    """The model on OpenRouter, sharing the process's rate limiter."""
    used = model_settings(model, reasoning_effort)
    effort = used["reasoning_effort"]
    per_minute = os.getenv("MODEL_REQUESTS_PER_MINUTE")
    return ChatOpenAI(
        model=used["model"],
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == NO_EFFORT else effort,
        timeout=MODEL_TIMEOUT,
        max_retries=0,
        rate_limiter=rate_limiter(float(per_minute)) if per_minute else None,
    )


def usage(reply: AIMessage) -> dict[str, Any]:
    """One model call's tokens and its cost, as OpenRouter reports them."""
    tokens = reply.usage_metadata or {"input_tokens": 0, "output_tokens": 0}
    return {
        "input_tokens": tokens["input_tokens"],
        "output_tokens": tokens["output_tokens"],
        "cost": reply.response_metadata.get("token_usage", {}).get("cost", 0.0),
    }


def build_pool(url: str) -> ConnectionPool[Connection[DictRow]]:
    """A pool of at most POOL_SIZE connections, where a graph waits for a free
    connection rather than fails. It prepares no statements, which Supabase's
    transaction pooler can't keep."""
    return ConnectionPool(
        url,
        min_size=1,
        max_size=POOL_SIZE,
        timeout=POOL_TIMEOUT,
        open=False,
        kwargs={
            "autocommit": True,
            "prepare_threshold": None,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )


@cache
def pool() -> ConnectionPool[Connection[DictRow]]:
    """The process's one pool on Supabase, opened with the checkpoint tables; closed
    again if that fails, for the next call to try."""
    opened = build_pool(os.environ["DATABASE_URL"])
    try:
        opened.open(wait=True, timeout=OPEN_TIMEOUT)
        with opened.connection() as conn:
            conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
        PostgresSaver(opened).setup()
    except Exception:
        opened.close()
        raise
    atexit.register(opened.close)
    return opened


@cache
def memory() -> InMemorySaver:
    """The one checkpointer in memory, when there is no DATABASE_URL."""
    return InMemorySaver()


def checkpointer() -> BaseCheckpointSaver[Any]:
    """A checkpointer for one graph run: a saver of its own on the shared pool,
    since a saver holds a lock around every read and write, or the one in memory.
    """
    if not os.getenv("DATABASE_URL"):
        return memory()
    return PostgresSaver(pool())


def traced(session_id: str, tags: list[str]) -> RunnableConfig:
    """Trace a thread in Langfuse under its own session, with its tags, when
    Langfuse's keys are set."""
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return {}
    metadata: dict[str, Any] = {"langfuse_session_id": session_id}
    if tags:
        metadata["langfuse_tags"] = tags
    return {"callbacks": [CallbackHandler()], "metadata": metadata}


def aws_session() -> boto3.Session:
    """The agent's identity on AWS: the credentials boto3 finds, in AWS_REGION when
    it's set, which boto3 doesn't read, or else in the region boto3 finds."""
    return boto3.Session(region_name=os.getenv("AWS_REGION"))


def memory_store() -> BaseStore | None:
    """AgentCore Memory as the claim graph's store when UNDERCOVER_MEMORY_ID is
    set, read now, in the AWS CLI's region; else no store."""
    memory_id = os.getenv("UNDERCOVER_MEMORY_ID")
    if not memory_id:
        return None
    return AgentCoreMemoryStore(
        memory_id=memory_id, region_name=aws_session().region_name
    )
