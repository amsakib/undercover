"""The claim agent's side sends its key on every call, and nobody else's calls carry
it."""

import httpx
import pytest

from agent import api
from backend.tests.tokens import AGENT_KEY


@pytest.fixture
def sent(monkeypatch):
    """The headers of each request the backend is sent."""
    found = []

    def answer(request):
        found.append(request.headers)
        return httpx.Response(200, json={"status": "ok"})

    client = httpx.Client(
        base_url="http://backend", transport=httpx.MockTransport(answer)
    )
    monkeypatch.setattr(api, "backend", lambda: client)
    return found


def test_every_call_sends_the_key_read_when_it_is_sent(sent, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_API_KEY", "set-after-import")
    api.claims()
    assert [headers["X-API-Key"] for headers in sent] == ["set-after-import"]


def test_a_request_with_a_sign_in_carries_no_key(sent):
    api.send("GET", "/claims", {"Authorization": "Bearer a-sign-in"})
    (headers,) = sent
    assert headers["Authorization"] == "Bearer a-sign-in"
    assert "X-API-Key" not in headers
    assert AGENT_KEY not in str(headers.raw)
