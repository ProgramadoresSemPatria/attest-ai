"""What grading and feedback read: the stored evidence of one finished assessment (BR-006, BR-007, BR-015).

Built by the use case from what the server stored, never from a request (BR-004). Holds no expected
solution and no hidden test content: only their counts. The answer key goes apart, to the feedback check.
"""

from dataclasses import dataclass, field

from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class TestOutcome:
    """How many of the hidden tests the server's execution passed (BR-004)."""

    __test__ = False  # not a pytest class

    passed: int
    total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class TelemetryEvidence:
    """Telemetry the browser sent (BR-005). Forgeable: it steers and weighs, never fails a candidate alone."""

    paste_count: int
    pasted_snippets: tuple[str, ...]
    tab_switches: int
    time_spent_seconds: int


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewTurn:
    question: str
    answer: str
    # The submitted-code lines the accepted question cited (BR-006); None for a turn stored without them.
    citation: CodeCitation | None = None
    # The points a good answer covers, for a prepared question of a Blueprint (BR-018). Only the grading
    # prompt may carry them: never the interview's, the feedback's or a response.
    answer_points: tuple[str, ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class EvaluationEvidence:
    track: Track
    challenge_statement: str
    submitted_code: str
    tests: TestOutcome
    executions: int
    # D-05 is open: no route serves hints yet, so the count may be unknown.
    hints_used: int | None
    # Malformed telemetry is discarded and the assessment continues without it (BR-005).
    telemetry: TelemetryEvidence | None
    turns: tuple[InterviewTurn, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class AnswerKey:
    """The challenge's expected solution and hidden tests as text (BR-002). Only to check output for leaks."""

    expected_solution: str
    hidden_tests: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelPrompt:
    """A system and a user message for the shared AI port's `complete_structured`."""

    system: str
    user: str
