"""Deterministic stand-ins for the evaluation tests. No live provider is ever called.

`ScriptedTextModel` implements the approved shared `TextModel` interface (`complete(system, user) -> str`).
`parse_structured` mirrors only the parsing step of the platform's `complete_structured`: strict JSON into the
schema. It is a test helper, not a port: retries, fallback and deadlines belong to the AI platform.
"""

from dataclasses import replace

from pydantic import BaseModel

from src.application.dto.evaluation import (
    AnswerKey,
    EvaluationEvidence,
    InterviewTurn,
    TelemetryEvidence,
    TestOutcome,
)
from src.domain.value_objects.track import Track


class ProviderDown(Exception):
    """Stands in for the platform's `AiUnavailable` until it is merged."""


class ScriptedTextModel:
    def __init__(self, *replies: str | Exception) -> None:
        self._replies = list(replies)
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


async def parse_structured[T: BaseModel](
    model: ScriptedTextModel, system: str, user: str, schema: type[T]
) -> T:
    return schema.model_validate_json(await model.complete(system, user))


SUBMITTED_CODE = """SELECT customer_id,
       ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY created_at DESC) AS rn
FROM orders
WHERE status = 'paid'"""

ANSWER_ONE = "I used ROW_NUMBER instead of RANK because ties on created_at must still yield one row."
ANSWER_TWO = "Filtering paid orders first keeps refunds out of the latest-order window."

EXPECTED_SOLUTION = """WITH ranked AS (
  SELECT customer_id, amount, ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY created_at DESC, id DESC)
    AS rn
  FROM orders WHERE status = 'paid'
)
SELECT customer_id, amount FROM ranked WHERE rn = 1;"""


def evidence(
    turns: int = 2, *, code: str = SUBMITTED_CODE, answers: tuple[str, ...] | None = None
) -> EvaluationEvidence:
    texts = (
        answers if answers is not None else (ANSWER_ONE, ANSWER_TWO, *(f"Answer {n}." for n in range(3, 9)))
    )
    return EvaluationEvidence(
        track=Track.DATA_ENGINEER,
        challenge_statement="Return the latest paid order per customer.",
        submitted_code=code,
        tests=TestOutcome(passed=4, total=5),
        executions=3,
        hints_used=None,
        telemetry=TelemetryEvidence(
            paste_count=1,
            pasted_snippets=("PARTITION BY customer_id",),
            tab_switches=2,
            time_spent_seconds=900,
        ),
        turns=tuple(
            InterviewTurn(question=f"Question {index + 1}?", answer=texts[index]) for index in range(turns)
        ),
    )


# The team's points for the second question, as a prepared question of a Blueprint has them (BR-018).
GOOD_ANSWER_POINTS = ("Refunds would change the latest order", "The filter runs before the window")


def evidence_with_points() -> EvaluationEvidence:
    case = evidence()
    prepared = replace(case.turns[1], answer_points=GOOD_ANSWER_POINTS)
    return replace(case, turns=(case.turns[0], prepared))


ANSWER_KEY = AnswerKey(
    expected_solution=EXPECTED_SOLUTION,
    hidden_tests=("customer 7 with two orders at the same instant", "expected rows: (7, 120.50), (9, 15.00)"),
)
