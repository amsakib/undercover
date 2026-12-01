import psycopg
import pytest
from sqlalchemy import QueuePool, func, select

from backend.db import build_engine, database_url, engine, reseed
from backend.tables import claims, decisions, runs, steps

SUPABASE = "postgresql://postgres.ref:secret@aws-0-eu.pooler.supabase.com:5432/postgres"


def test_sqlite_without_database_url(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "x.db"))
    url = database_url()
    assert url.drivername == "sqlite"
    assert url.database == str(tmp_path / "x.db")


class Connected(Exception):
    pass


def test_supabase_with_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", SUPABASE)
    url = database_url()
    assert url.drivername == "postgresql+psycopg"
    built = build_engine(url)
    assert isinstance(built.pool, QueuePool)
    assert built.pool.size() == 4
    assert built.pool._max_overflow == 0

    def connect(*args, **kwargs):
        raise Connected(kwargs["options"])

    monkeypatch.setattr(psycopg, "connect", connect)
    with pytest.raises(Connected, match="-c search_path=undercover"):
        built.connect()


def test_reseed_empties_the_database(client):
    client.post("/api/claims/CLM-1001/start", json={"thread_id": "thread-1"})
    client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": "decline",
            "payout": 0,
            "reasons": "Not covered.",
            "policy_section": "Section 2",
        },
    )
    run = client.post(
        "/api/dispatches",
        json={"concurrency": 3, "model": "stub", "reasoning_effort": "none"},
    )
    assert run.status_code == 200
    reseed()
    with engine().connect() as conn:
        count = conn.scalar(select(func.count()).select_from(claims))
        statuses = set(conn.scalars(select(claims.c.status)))
        leftovers = [
            conn.scalar(select(func.count()).select_from(t))
            for t in (decisions, steps, runs)
        ]
    assert count == 25
    assert statuses == {"waiting"}
    assert leftovers == [0, 0, 0]
