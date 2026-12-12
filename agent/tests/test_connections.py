"""The checkpoint pool through either of Supabase's poolers, and the agent's region on
AWS."""

from typing import Any

import pytest

from agent import connections


def test_the_pool_prepares_no_statements():
    built: Any = connections.build_pool("postgresql://user:pass@127.0.0.1:9/db")
    assert built.kwargs["prepare_threshold"] is None


@pytest.mark.parametrize(
    ("region", "found"), [("eu-west-1", "eu-west-1"), (None, "eu-west-2")]
)
def test_the_aws_session_takes_its_region_from_aws_region(monkeypatch, region, found):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    monkeypatch.delenv("AWS_REGION", raising=False)
    if region:
        monkeypatch.setenv("AWS_REGION", region)
    assert connections.aws_session().region_name == found
