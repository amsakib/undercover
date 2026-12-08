"""The backend on AWS Lambda behind a Function URL: the handler, the dashboard it
serves, its database connections and what it needs from its environment."""

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi.testclient import TestClient
from mangum.types import LambdaContext
from sqlalchemy import make_url
from sqlalchemy.pool import NullPool
from starlette.routing import Mount

from backend import db
from backend.main import app, handler
from backend.tests.tokens import agent_headers, headers

BACKEND = Path(__file__).parent.parent
CONTEXT = cast(LambdaContext, SimpleNamespace())
POSTGRES = make_url("postgresql+psycopg://user:secret@pooler.example:6543/postgres")


def function_url_event(path):
    """A request as a Lambda Function URL sends it."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "undercover.lambda-url.example.on.aws"},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
                "userAgent": "test",
            },
            "domainName": "undercover.lambda-url.example.on.aws",
            "requestId": "test",
            "routeKey": "$default",
            "stage": "$default",
        },
        "isBase64Encoded": False,
    }


def serve_dashboard_from(monkeypatch, directory):
    mount = next(r for r in app.routes if isinstance(r, Mount))
    monkeypatch.setattr(mount.app, "all_directories", [directory])


@pytest.fixture
def built(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<title>UnderCover</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('UnderCover')")
    serve_dashboard_from(monkeypatch, tmp_path)


def test_the_lambda_handler_answers_a_function_url_request():
    response = handler(function_url_event("/api/health"), CONTEXT)
    assert response["statusCode"] == 200
    assert response["body"] == '{"status":"ok"}'


def test_the_lambda_handler_serves_the_dashboard(built):
    response = handler(function_url_event("/"), CONTEXT)
    assert response["statusCode"] == 200
    assert "<title>UnderCover</title>" in response["body"]


def test_the_backend_serves_the_built_dashboard(built):
    nobody = TestClient(app)
    assert "<title>UnderCover</title>" in nobody.get("/").text
    assert nobody.get("/assets/app.js").text == "console.log('UnderCover')"
    missing = nobody.get("/api/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Not Found"}
    assert nobody.get("/%2e%2e/pyproject.toml").status_code == 404


def test_with_no_dashboard_build_only_the_api_answers(tmp_path, monkeypatch):
    serve_dashboard_from(monkeypatch, tmp_path / "dist")
    nobody = TestClient(app)
    assert nobody.get("/").status_code == 404
    assert nobody.get("/api/health").status_code == 200


def test_on_lambda_each_request_opens_its_own_connection(monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "undercover")
    built_with = {}
    create_engine = db.create_engine

    def spy(url, **kwargs):
        built_with.update(kwargs)
        return create_engine(url, **kwargs)

    monkeypatch.setattr(db, "create_engine", spy)
    engine = db.build_engine(POSTGRES)
    assert isinstance(engine.pool, NullPool)
    assert built_with["connect_args"]["prepare_threshold"] is None
    assert built_with["connect_args"]["options"] == "-c search_path=undercover"


def test_off_lambda_the_pool_is_as_before(monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    engine = db.build_engine(POSTGRES)
    assert engine.pool.size() == db.POOL_SIZE  # type: ignore[attr-defined]


def test_on_lambda_the_database_is_not_prepared(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "undercover")
    prepared = []
    monkeypatch.setattr(db, "prepare", prepared.append)
    db.engine_for(make_url(f"sqlite:///{tmp_path / 'lambda.db'}"))
    db.engine_for.cache_clear()
    assert prepared == []


def test_the_backend_imports_nothing_from_the_agent():
    for path in BACKEND.rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = (
                [a.name for a in node.names] if isinstance(node, ast.Import) else []
            ) + ([node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not any(n.split(".")[0] == "agent" for n in names), path


def test_the_backend_answers_with_only_its_three_settings(client, monkeypatch):
    for name in ("UNDERCOVER_AGENT", "JUDGE_URL", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    nobody = TestClient(app)
    assert nobody.get("/api/claims", headers=agent_headers()).status_code == 200
    assert nobody.get("/api/settings", headers=headers()).status_code == 200
    assert nobody.get("/api/evaluations", headers=headers()).status_code == 200
