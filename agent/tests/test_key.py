"""The agent sends its key on every call, and its service won't start without it."""

import httpx
import pytest
from fastapi.testclient import TestClient

from agent import api, service


def test_every_call_sends_the_key_read_when_it_is_sent(monkeypatch):
    sent = []

    def answer(request):
        sent.append(request.headers["X-API-Key"])
        return httpx.Response(200, json={"status": "ok"})

    client = httpx.Client(
        base_url="http://backend", transport=httpx.MockTransport(answer)
    )
    monkeypatch.setattr(api, "backend", lambda: client)
    monkeypatch.setenv("UNDERCOVER_API_KEY", "set-after-import")
    api.claims()
    assert sent == ["set-after-import"]


def test_the_service_refuses_to_start_without_the_key(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_KEY")
    with (
        pytest.raises(RuntimeError, match="UNDERCOVER_API_KEY"),
        TestClient(service.app),
    ):
        pass
