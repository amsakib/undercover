"""Work one claim: `uv run -m agent CLM-1001`.

The whole queue is worked by a dispatch, started from the dashboard.
"""

import argparse
import sys

from dotenv import load_dotenv

from agent import api, harness


def work_one(claim_id: str) -> None:
    """Carry on with claims in progress, then work one claim, trying it a second
    time if it fails once."""
    try:
        assignment = harness.current_assignment()
        for claim in harness.in_progress():
            print(harness.work(claim["claim_id"], assignment))
        print(harness.work(claim_id, assignment))
        if api.claim(claim_id)["status"] == "waiting":
            print(harness.work(claim_id, assignment))
    except harness.PASSED_ON as error:
        print(f"Stopped by the model provider: {error}. The claim stays in progress.")


def parse(argv: list[str]) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_id", help="the claim to work, such as CLM-1001")
    return parser.parse_args(argv)


def cli(argv: list[str]) -> None:
    """Work the claim named on the command line."""
    work_one(parse(argv).claim_id)


if __name__ == "__main__":
    load_dotenv(override=True)
    cli(sys.argv[1:])
