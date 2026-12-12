"""Each run's claim agents work from the run's version of the configuration."""

import re
from pathlib import Path

import pytest

from agent import dispatcher
from agent.tests.stubs import declines, new_dispatch, on_model
from backend.tests.test_configuration import make_current

AGENT = Path(__file__).parent.parent


@pytest.mark.parametrize(
    ("model_name", "used"),
    [
        (None, ("google/gemini-3.5-flash-lite", "low")),
        ("openrouter/free", ("openrouter/free", "default")),
    ],
)
def test_a_dispatch_works_from_the_current_version_on_the_model_it_records(
    monkeypatch, model_name, used
):
    if model_name:
        monkeypatch.setenv("MODEL_NAME", model_name)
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
    run = new_dispatch(["CLM-1001"])
    assert run["version"] == 2
    assert (run["model"], run["reasoning_effort"]) == used
    dispatcher.dispatch(run)
    assert seen[0].text.startswith("You are version 2.\n\n## The policy wording's")
    assert models == [used]


def test_the_claim_agents_client_has_no_way_to_a_versions_scores():
    paths = re.findall(r'"(/[^"]*)"', (AGENT / "api.py").read_text())
    configuration = [p for p in paths if p.startswith("/configuration")]
    assert configuration == [
        "/configuration/versions/{number}/agent",
        "/configuration/current/agent",
    ]
