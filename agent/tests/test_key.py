"""The agent sends its key on every call."""

import httpx

from agent import api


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
