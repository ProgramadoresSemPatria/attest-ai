"""Assessment requests and answers (BR-001 to BR-007, BR-014, BR-015). Owner-only; never public (BR-009).

Every response field is listed here and filled one by one from the stored assessment. None carries the
expected solution, a hidden case or a hidden test's result rows (BR-002, BR-015): only how many tests passed.
Telemetry is accepted as any JSON and parsed apart, so a malformed one is dropped and the submission goes on
(BR-005).
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, JsonValue, StringConstraints

from src.application.dto.challenge import Cell, ExecutionFailure
from src.domain.policies.certificate_record import SCORE_MAX, SCORE_MIN
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.presentation.schemas.auth import ApiModel

CODE_MAX_CHARS = 20000
ANSWER_MAX_CHARS = 4000
SNIPPET_MAX_CHARS = 2000
SNIPPETS_MAX = 20

Score = Annotated[int, Field(ge=SCORE_MIN, le=SCORE_MAX)]
_Code = Annotated[str, StringConstraints(min_length=1, max_length=CODE_MAX_CHARS, pattern=r"\S")]
_Answer = Annotated[str, StringConstraints(min_length=1, max_length=ANSWER_MAX_CHARS, pattern=r"\S")]


# Requests


class StartAssessmentRequest(ApiModel):
    track: Track = Field(..., description="Challenge track (BR-001)")


class AssessmentRequest(ApiModel):
    assessment_id: UUID


class SubmitRequest(ApiModel):
    """Only the id, the code and the telemetry are read. Any other field, a test result or a score the
    browser claims included, is ignored rather than refused (BR-004: such a submission is graded as the server
    finds it)."""

    model_config = ConfigDict(extra="ignore")

    assessment_id: UUID
    code: _Code
    # Any JSON: parsed by `TelemetryIn`, and dropped when it does not fit (BR-005).
    telemetry: JsonValue = None


class RespondRequest(ApiModel):
    assessment_id: UUID
    turn: Annotated[int, Field(ge=1, le=9)]
    answer: _Answer


class TelemetryIn(ApiModel):
    """What the browser records (BR-005). Forgeable: it steers questions, never fails a candidate alone."""

    paste_count: Annotated[int, Field(ge=0, le=100_000)]
    pasted_snippets: Annotated[
        tuple[Annotated[str, StringConstraints(max_length=SNIPPET_MAX_CHARS)], ...],
        Field(max_length=SNIPPETS_MAX),
    ]
    tab_switches: Annotated[int, Field(ge=0, le=100_000)]
    time_spent_seconds: Annotated[int, Field(ge=0, le=7 * 24 * 3600)]


# Responses


class ChallengeOut(ApiModel):
    seed: int
    statement: str
    dataset_sql: str


class QueryResultOut(ApiModel):
    """The candidate's own result on the visible dataset, or why it gave none."""

    outcome: Literal["rows", "failed"]
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[Cell, ...], ...] = ()
    truncated: bool = False
    failure: ExecutionFailure | None = None
    # Only for a SQL error: DuckDB's message about the candidate's own query.
    message: str | None = None


class SubmissionOut(ApiModel):
    tests_passed: int
    tests_total: int
    executions: int
    stopped: ExecutionFailure | None
    result: QueryResultOut | None
    submitted_at: datetime


class CitationOut(ApiModel):
    line_start: int
    line_end: int
    snippet: str


class TurnOut(ApiModel):
    turn: int
    question: str
    citation: CitationOut
    answer: str | None


class ReportOut(ApiModel):
    """The three validated scores (BR-007). No weights, final score or pass: D-03."""

    technical_score: Score
    reasoning_score: Score
    independence_score: Score


class FeedbackPointOut(ApiModel):
    text: str
    evidence: str


class FeedbackOut(ApiModel):
    """The four parts of BR-015, tied to the candidate's code and answers; never the answer key."""

    strengths: tuple[FeedbackPointOut, ...]
    mistakes: tuple[FeedbackPointOut, ...]
    improvements: tuple[FeedbackPointOut, ...]
    recommendations: tuple[str, ...]


class AssessmentOut(ApiModel):
    assessment_id: UUID
    track: Track
    status: AssessmentStatus
    created_at: datetime
    ended_at: datetime | None
    challenge: ChallengeOut
    submission: SubmissionOut | None
    turns: tuple[TurnOut, ...]
    interview_finished: bool
    report: ReportOut | None
    feedback: FeedbackOut | None


class InterviewStepOut(ApiModel):
    """After a submission or an answer: the question now waiting, or none once the interview has ended."""

    assessment: AssessmentOut
    question: TurnOut | None
    interview_finished: bool
