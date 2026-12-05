"""A stand-in for Jev's answers. No test calls the judge."""

from openrouter.components import DecisionsResponse

PROBABILITIES = {"0": 0.1, "1": 0.2, "2": 0.45, "3": 0.25}


def response(score=1.85, probabilities=None, cost=0.0004):
    return DecisionsResponse.model_validate(
        {
            "answers": {
                "grade": {
                    "type": "score",
                    "score": score,
                    "probabilities": probabilities or PROBABILITIES,
                },
                "same_grounds": {"type": "noul", "noul": 0.8},
                "same_section": {"type": "noul", "noul": 0.3},
            },
            "model": "typesafe/jev-1.13",
            "usage": {"input_tokens": 400, "output_tokens": 3, "cost": cost},
        }
    )


class Judge:
    """Records each state it is asked about and answers with a fixed grade."""

    def __init__(self):
        self.asked = []
        self.answer = response()

    def __call__(self, state):
        self.asked.append(state)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer
