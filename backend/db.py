"""The UnderCover database: Supabase when DATABASE_URL is set, otherwise SQLite.

Every table is in the `undercover` schema on Postgres, set as the connection's
search path, so each query is written once for both databases.

On AWS Lambda (AWS_LAMBDA_FUNCTION_NAME set) each request opens its own
connection, through Supabase's transaction pooler, which can't keep prepared
statements, and the database is never created or seeded from there.
"""

import os
import threading
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, HTTPException
from sqlalchemy import (
    URL,
    Connection,
    Engine,
    Table,
    create_engine,
    func,
    make_url,
    select,
    text,
)
from sqlalchemy.pool import NullPool

from backend.seed import seed
from backend.tables import claims, metadata, settings

DEFAULT_PATH = Path(__file__).parent / "undercover.db"
SCHEMA = "undercover"
POOL_SIZE = 4
POOL_RECYCLE_SECONDS = 300
POOL_TIMEOUT_SECONDS = 600
PREPARING = threading.Lock()


def database_url() -> URL:
    """Supabase's session pooler from DATABASE_URL, or the SQLite file."""
    url = os.getenv("DATABASE_URL")
    if url:
        return make_url(url).set(drivername="postgresql+psycopg")
    path = os.getenv("UNDERCOVER_DB") or str(DEFAULT_PATH)
    return URL.create("sqlite", database=path)


def on_lambda() -> bool:
    """Whether the backend is running on AWS Lambda."""
    return bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def build_engine(url: URL) -> Engine:
    """An engine for the database, at most POOL_SIZE connections on Postgres, where
    a request waits for a free connection rather than fails, or a connection for
    each request on Lambda."""
    if url.drivername == "sqlite":
        return create_engine(
            url, connect_args={"timeout": 10, "check_same_thread": False}
        )
    if on_lambda():
        return create_engine(
            url,
            poolclass=NullPool,
            connect_args={
                "options": f"-c search_path={SCHEMA}",
                "prepare_threshold": None,
            },
        )
    return create_engine(
        url,
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_timeout=POOL_TIMEOUT_SECONDS,
        pool_recycle=POOL_RECYCLE_SECONDS,
        connect_args={"options": f"-c search_path={SCHEMA}"},
    )


def prepare(engine: Engine) -> None:
    """Create the schema and the tables, and seed them when they are empty."""
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
        metadata.create_all(conn)
        if conn.scalar(select(func.count()).select_from(claims)) == 0:
            seed(conn)


@cache
def engine_for(url: URL) -> Engine:
    """The one prepared engine for a database in this process; on Lambda the
    database is already prepared."""
    engine = build_engine(url)
    if not on_lambda():
        prepare(engine)
    return engine


def engine() -> Engine:
    """The prepared engine for the database in the environment, prepared once
    even when the first requests arrive together."""
    with PREPARING:
        return engine_for(database_url())


def reseed() -> None:
    """Empty the database, the agent's saved progress included, and seed it again."""
    url = database_url()
    fresh = build_engine(url)
    with fresh.begin() as conn:
        if fresh.dialect.name == "postgresql":
            conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        else:
            metadata.drop_all(conn)
    prepare(fresh)
    fresh.dispose()
    engine_for.cache_clear()


def get_db() -> Iterator[Connection]:
    """Open a database connection for one request."""
    with engine().connect() as conn:
        yield conn


DB = Annotated[Connection, Depends(get_db)]


def fetch(conn: Connection, table: Table, value: str) -> Any:
    """Return one record's data by its id, or raise a 404."""
    key = next(iter(table.primary_key))
    data = conn.scalar(select(table.c.data).where(key == value))
    if data is None:
        raise HTTPException(404, f"No {key.name} {value}")
    return data


def setting(conn: Connection, key: str) -> Any:
    """Read one stored setting."""
    return conn.scalar(select(settings.c.data).where(settings.c.key == key))
