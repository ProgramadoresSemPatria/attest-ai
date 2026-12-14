"""An assessment as its candidate sees it, and the requests of its steps (BR-002 to BR-007, BR-015, BR-017).

Owner-only, never public (BR-009). Every response field is listed here and filled one by one from the stored
assessment. None carries the answer key: no expected solution, hidden dataset or hidden test, no prepared
question before it is asked, and of the hidden tests only how many passed (BR-002, BR-015). Telemetry is
accepted as any JSON and parsed apart, so a malformed one is dropped and the submission goes on (BR-005).
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from src.application.dto.assessment import AssessmentSummary, QuestionSource, StoredAssessment, StoredTurn
from src.application.services.feedback import CandidateFeedback, FeedbackPoint
from src.application.services.submission_document import answered_codes, locate
from src.application.use_cases.assessments import AccountAssessments, Availability
from src.domain.entities.report import Report
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.not_passed_reason import NotPassedReason
from src.domain.value_objects.track import Track
from src.presentation.schemas.challenge import PartResponse, part_response

CODE_MAX_CHARS = 300_000  # as `POST /challenge/execute`
# More than any track's parts; the exact count is the stored challenge's, checked by the use case.
PARTS_MAX = 5
ANSWER_MAX_CHARS = 4000
SNIPPET_MAX_CHARS = 2000
SNIPPETS_MAX = 20

_Answer = Annotated[str, StringConstraints(min_length=1, max_length=ANSWER_MAX_CHARS, pattern=r"\S")]


# Requests


class AssessmentRequest(BaseModel):
    assessment_id: UUID


class SubmitRequest(BaseModel):
    """The id, each part's code in the challenge's order (blank for a part left unanswered) and the
    telemetry. Any other field, a test result or a score the browser claims included, is ignored rather than
    refused (BR-004: the submission is graded as the server finds it)."""

    model_config = ConfigDict(extra="ignore")

    assessment_id: UUID
    parts: Annotated[
        tuple[Annotated[str, StringConstraints(max_length=CODE_MAX_CHARS)], ...],
        Field(min_length=1, max_length=PARTS_MAX),
    ]
    # Any JSON: parsed by `TelemetryIn`, and dropped when it does not fit (BR-005).
    telemetry: JsonValue = None


class RespondRequest(BaseModel):
    assessment_id: UUID
    turn: Annotated[int, Field(ge=1, le=9, description="The question's position, from 1")]
    answer: _Answer


class TelemetryIn(BaseModel):
    """What the browser records (BR-005). Forgeable: it steers questions, never fails a candidate alone."""

    model_config = ConfigDict(extra="forbid", strict=True)

    paste_count: Annotated[int, Field(ge=0, le=100_000)]
    pasted_snippets: Annotated[
        tuple[Annotated[str, StringConstraints(max_length=SNIPPET_MAX_CHARS)], ...],
        Field(max_length=SNIPPETS_MAX),
    ]
    tab_switches: Annotated[int, Field(ge=0, le=100_000)]
    time_spent_seconds: Annotated[int, Field(ge=0, le=7 * 24 * 3600)]


# Responses


class PartSubmissionResponse(BaseModel):
    """One part as submitted: the candidate's own code and the server's counts, never a hidden test."""

    part: int
    code: str
    answered: bool
    visible_pass: bool
    visible_error: str | None
    hidden_passed: int
    hidden_total: int


class SubmissionResponse(BaseModel):
    parts: list[PartSubmissionResponse]
    executions: int
    submitted_at: datetime


class CitationResponse(BaseModel):
    """The lines of the part's own code an AI question is about, 1-based and inclusive."""

    line_start: int
    line_end: int
    snippet: str


class TurnResponse(BaseModel):
    """One question. `source` says whether the AI wrote it or it was prepared with the challenge (BR-006);
    a prepared one cites no code, so its `citation` is null."""

    turn: int
    part: int
    question: str
    source: QuestionSource
    citation: CitationResponse | None
    answer: str | None


class ReportResponse(BaseModel):
    """The BR-007 grade: technical competence from the hidden tests, reasoning and Independence from the
    validated AI proposal, the final score and the pass, all rounded down as shown."""

    technical_score: int
    reasoning_score: int
    independence_score: int
    final_score: int
    passed: bool


class FeedbackPointResponse(BaseModel):
    text: str
    evidence: str


class FeedbackResponse(BaseModel):
    """The four parts of BR-015, tied to the candidate's code and answers; never the answer key."""

    strengths: list[FeedbackPointResponse]
    mistakes: list[FeedbackPointResponse]
    improvements: list[FeedbackPointResponse]
    recommendations: list[str]


class AssessmentResponse(BaseModel):
    """`deadline`, `scenario` and `parts` are empty until the challenge is generated; each later field is
    null until its step is stored. `questions_total` is the interview's fixed length (0 before submitting)."""

    id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None = Field(description="When the challenge time ends, set by the server (BR-017)")
    ended_at: datetime | None
    not_passed_reasons: list[NotPassedReason]
    scenario: str | None
    parts: list[PartResponse]
    submission: SubmissionResponse | None
    turns: list[TurnResponse]
    questions_total: int
    interview_finished: bool
    report: ReportResponse | None
    feedback: FeedbackResponse | None


class InterviewStepResponse(BaseModel):
    """After a submission or an answer: the question now waiting, or none once the interview has ended (the
    assessment is then pending, graded or, with no part answered, not passed)."""

    assessment: AssessmentResponse
    question: TurnResponse | None
    interview_finished: bool


def assessment_response(assessment: StoredAssessment) -> AssessmentResponse:
    challenge = assessment.challenge
    submission = assessment.submission
    return AssessmentResponse(
        id=assessment.id,
        track=assessment.track,
        status=assessment.status,
        started_at=assessment.started_at,
        deadline=assessment.deadline,
        ended_at=assessment.ended_at,
        not_passed_reasons=list(assessment.not_passed_reasons),
        scenario=challenge.scenario if challenge else None,
        parts=[part_response(part) for part in challenge.parts] if challenge else [],
        submission=None
        if submission is None
        else SubmissionResponse(
            parts=[
                PartSubmissionResponse(
                    part=number,
                    code=part.code,
                    answered=part.answered,
                    visible_pass=part.visible_pass,
                    visible_error=part.visible_error,
                    hidden_passed=part.hidden_passed,
                    hidden_total=part.hidden_total,
                )
                for number, part in enumerate(submission.parts, start=1)
            ],
            executions=submission.executions,
            submitted_at=submission.submitted_at,
        ),
        turns=[turn_response(assessment, turn) for turn in assessment.turns],
        questions_total=assessment.questions_due,
        interview_finished=interview_finished(assessment),
        report=None if assessment.report is None else report_response(assessment.report),
        feedback=None if assessment.feedback is None else feedback_response(assessment.feedback),
    )


def interview_finished(assessment: StoredAssessment) -> bool:
    """No more answers are taken: the interview ended, or the submission answered no part."""
    if assessment.interview_ended_at is not None:
        return True
    return assessment.submission is not None and not assessment.submission.answered_parts


def turn_response(assessment: StoredAssessment, turn: StoredTurn) -> TurnResponse:
    citation = None
    if turn.citation is not None and assessment.submission is not None:
        submission = assessment.submission
        located = locate(turn.citation, answered_codes(submission.codes, submission.answered_parts))
        if located is not None:
            citation = CitationResponse(
                line_start=located.line_start, line_end=located.line_end, snippet=turn.citation.snippet
            )
    return TurnResponse(
        turn=turn.position,
        part=turn.part,
        question=turn.question,
        source=turn.source,
        citation=citation,
        answer=turn.answer,
    )


def report_response(report: Report) -> ReportResponse:
    return ReportResponse(
        technical_score=report.technical,
        reasoning_score=report.reasoning,
        independence_score=report.independence,
        final_score=report.final,
        passed=report.passed,
    )


def feedback_response(feedback: CandidateFeedback) -> FeedbackResponse:
    def points(entries: tuple[FeedbackPoint, ...]) -> list[FeedbackPointResponse]:
        return [FeedbackPointResponse(text=entry.text, evidence=entry.evidence) for entry in entries]

    return FeedbackResponse(
        strengths=points(feedback.strengths),
        mistakes=points(feedback.mistakes),
        improvements=points(feedback.improvements),
        recommendations=list(feedback.recommendations),
    )


def step_response(assessment: StoredAssessment, question: StoredTurn | None) -> InterviewStepResponse:
    return InterviewStepResponse(
        assessment=assessment_response(assessment),
        question=None if question is None else turn_response(assessment, question),
        interview_finished=interview_finished(assessment),
    )


class AssessmentSummaryResponse(BaseModel):
    """One assessment in the account's list: no challenge, code or score. `has_report` says the grade is
    stored (`POST /assessment/{id}/report` and the results page read it)."""

    id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None
    ended_at: datetime | None
    has_report: bool


class TrackAvailabilityResponse(BaseModel):
    """Whether `POST /challenge/generate` would start this track now, by the same rule. `opens_at` only for
    `waiting`; `assessment_id`, the assessment in progress, only for `in_progress`."""

    track: Track
    availability: Availability
    opens_at: datetime | None
    assessment_id: UUID | None


class WaitDaysResponse(BaseModel):
    """The configured waits of BR-014, in days, so the candidate reads the rule before starting. `same_track`
    after any outcome; `other_tracks` only after not passing (abandoned included); 0 is no wait."""

    same_track: int
    other_tracks: int


class AccountAssessmentsResponse(BaseModel):
    """The account's assessment in progress (generating ones left out), its finished ones newest first, and
    each track's availability, with the waits that will apply after the next one."""

    current: AssessmentSummaryResponse | None
    history: list[AssessmentSummaryResponse]
    tracks: list[TrackAvailabilityResponse]
    wait_days: WaitDaysResponse


def _summary(item: AssessmentSummary) -> AssessmentSummaryResponse:
    return AssessmentSummaryResponse(
        id=item.id,
        track=item.track,
        status=item.status,
        started_at=item.started_at,
        deadline=item.deadline,
        ended_at=item.ended_at,
        has_report=item.has_report,
    )


def account_assessments_response(overview: AccountAssessments) -> AccountAssessmentsResponse:
    return AccountAssessmentsResponse(
        current=None if overview.current is None else _summary(overview.current),
        history=[_summary(item) for item in overview.history],
        tracks=[
            TrackAvailabilityResponse(
                track=item.track,
                availability=item.availability,
                opens_at=item.opens_at,
                assessment_id=item.assessment_id,
            )
            for item in overview.tracks
        ],
        wait_days=WaitDaysResponse(
            same_track=overview.wait.days, other_tracks=overview.other_tracks_wait.days
        ),
    )
