"""The judge: Jev grades each of the claim agent's explanations against the
handler's reason, through OpenRouter's Decisions endpoint.

The endpoint is in alpha, so it is called here and nowhere else. The client
ignores an address set on it, so the address goes on each call, from JUDGE_URL.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from openrouter import OpenRouter
from openrouter.components import DecisionsResponse
from openrouter.utils import RetryConfig
from openrouter.utils.retries import BackoffStrategy

JEV = "typesafe/jev-1.13"
DEFAULT_URL = "https://openrouter.ai"
TIMEOUT_MS = 10_000
NO_RETRIES = RetryConfig("none", BackoffStrategy(0, 0, 1, 0), False)

# Jev numbers the grades by their position in the list, so F is 0 and A is 3
RUBRIC = {
    "F": "different grounds from the handler's reason, or it contradicts the "
    "handler's reason",
    "C": "partly the same as the handler's reason: one of the handler's grounds "
    "or the section is missing, or it adds a ground the handler did not give",
    "B": "the same grounds and the same section of the policy wording as the "
    "handler's reason",
    "A": "the same grounds and section as the handler's reason, and clearly better "
    "expressed: clearer for the customer, with the section and the figures, "
    "shorter, and no jargon",
}
GRADES = list(RUBRIC)

JUDGE_QUESTIONS: Any = {
    "grade": {
        "type": "score",
        "instructions": "An expert claims handler decided a travel insurance claim "
        "and gave `handler.reason`, resting on `handler.reference`. Grade how well "
        "`agent.reason` explains the same decision.",
        "criteria": [f"{letter}: {text}" for letter, text in RUBRIC.items()],
    },
    "same_grounds": {
        "type": "noul",
        "instructions": "`agent.reason` gives the same main grounds for the "
        "decision as `handler.reason`",
    },
    "same_section": {
        "type": "noul",
        "instructions": "`agent.section` is the same section of the policy wording "
        "as `handler.reference`",
    },
}

UNDECIDED = {
    "score": 0.0,
    "letter": "F",
    "same_grounds": 0.0,
    "same_section": 0.0,
    "cost": 0.0,
}


def judge_url() -> str:
    """The origin of the Decisions endpoint, from JUDGE_URL or OpenRouter's."""
    return os.getenv("JUDGE_URL") or DEFAULT_URL


def ask(state: dict[str, Any]) -> DecisionsResponse:
    """Ask Jev the three questions about one claim, once, within 10 seconds."""
    client = OpenRouter(api_key=os.environ["OPENROUTER_API_KEY"])
    return client.alpha.decisions.create(
        model=JEV,
        state=state,
        questions=JUDGE_QUESTIONS,
        server_url=judge_url(),
        timeout_ms=TIMEOUT_MS,
        retries=NO_RETRIES,
    )


def answer(response: DecisionsResponse, name: str) -> Any:
    """One answer from Jev's response."""
    return response.answers[name]


def grade(
    handler: dict[str, Any], agent: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Grade one claim: the score is Jev's, the letter the most likely grade.

    A claim the agent didn't decide is an F without asking. A claim the judge
    can't grade, or any claim without an OpenRouter key, is not graded (None).
    """
    if agent is None:
        return UNDECIDED
    if not os.getenv("OPENROUTER_API_KEY"):
        return None
    try:
        response = ask({"handler": handler, "agent": agent})
    except Exception:  # noqa: BLE001 any failure of the call leaves it not graded
        return None
    graded = answer(response, "grade")
    probabilities = graded.probabilities
    return {
        "score": graded.score,
        "letter": GRADES[int(max(probabilities, key=probabilities.get))],
        "same_grounds": answer(response, "same_grounds").noul,
        "same_section": answer(response, "same_section").noul,
        "cost": response.usage.cost or 0.0,
    }


def grade_all(
    claims: list[tuple[dict[str, Any], dict[str, Any] | None]],
) -> list[dict[str, Any] | None]:
    """Grade every claim at once, so the whole set takes about one call's time."""
    if not claims:
        return []
    with ThreadPoolExecutor(max_workers=len(claims)) as pool:
        return list(pool.map(lambda claim: grade(*claim), claims))
