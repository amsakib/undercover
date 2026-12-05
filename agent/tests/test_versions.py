"""Each run's claim agents work from the run's version of the configuration."""

import re
from pathlib import Path

from langchain_core.messages import SystemMessage

from agent import api, dispatcher
from agent.tests.stubs import declines, on_model
from backend.tests.test_configuration import make_current

AGENT = Path(__file__).parent.parent


def test_a_dispatch_works_from_the_current_version(monkeypatch):
    make_current("You are version 2.")
    seen, models = [], []

    def recording(model, effort):
        models.append((model, effort))
        llm = declines()
        real = llm._generate

        def generate(messages, *args, **kwargs):
            seen.append(messages[0])
            return real(messages, *args, **kwargs)

        object.__setattr__(llm, "_generate", generate)
        return llm

    on_model(monkeypatch, lambda: None)
    monkeypatch.setattr("agent.connections.chat_model", recording)
    run = api.create_dispatch(
        {"concurrency": 3, "model": "m", "reasoning_effort": "low"}
    )
    assert run["version"] == 2
    one = {c["claim_id"] for c in run["claims"]} - {"CLM-1001"}
    dispatcher.dispatch(run, one)
    assert seen[0] == SystemMessage("You are version 2.")
    assert models == [("google/gemini-3.5-flash-lite", "low")]


def test_the_claim_agents_client_has_no_way_to_a_versions_scores():
    paths = re.findall(r'"(/[^"]*)"', (AGENT / "api.py").read_text())
    configuration = [p for p in paths if p.startswith("/configuration")]
    assert configuration == [
        "/configuration/versions/{number}/agent",
        "/configuration/current/agent",
    ]
