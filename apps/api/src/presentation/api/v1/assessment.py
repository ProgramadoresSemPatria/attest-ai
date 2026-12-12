"""The logged-in candidate's own assessment: read it, get its report and feedback, abandon it.

Owner-only (BR-014, BR-015): another account's assessment answers the same 404 as an unknown one. Every
answer is `no-store`. The report and the feedback are separate calls, each with the route's AI deadline, and
each stored once: calling again returns what is stored, and a failed feedback keeps the stored report. When no
provider answers, the call answers 503 and the assessment stays pending; the same call resumes it (BR-006).
"""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.application.dto.assessment import AssessmentRecord, StoredTurn
from src.application.dto.challenge import QueryOutcome, QueryRows
from src.application.services.feedback import CandidateFeedback, FeedbackPoint
from src.domain.value_objects.report_scores import ReportScores
from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.challenge import AssessmentLifecycleDep, no_store
from src.presentation.schemas.assessment import (
    AssessmentOut,
    AssessmentRequest,
    ChallengeOut,
    CitationOut,
    FeedbackOut,
    FeedbackPointOut,
    InterviewStepOut,
    QueryResultOut,
    ReportOut,
    SubmissionOut,
    TurnOut,
)

router = APIRouter(prefix="/assessment", tags=["Assessment"], dependencies=[Depends(no_store)])


@router.get("/{assessment_id}", response_model=AssessmentOut)
async def read_assessment(
    assessment_id: UUID, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> AssessmentOut:
    return assessment_out(await lifecycle.view(account.id, assessment_id))


@router.post("/report", response_model=ReportOut)
async def report(
    payload: AssessmentRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> ReportOut:
    """The report's three scores, graded once after the interview ends (BR-007). No pass: D-03."""
    with route_ai_operation():
        scores = await lifecycle.report(account.id, payload.assessment_id)
    return report_out(scores)


@router.post("/feedback", response_model=FeedbackOut)
async def feedback(
    payload: AssessmentRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> FeedbackOut:
    """The private feedback, written once after the report (BR-015)."""
    with route_ai_operation():
        written = await lifecycle.feedback(account.id, payload.assessment_id)
    return feedback_out(written)


@router.post("/abandon", response_model=AssessmentOut)
async def abandon(
    payload: AssessmentRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> AssessmentOut:
    """End the assessment in progress as abandoned (BR-014): not passed, no certificate."""
    return assessment_out(await lifecycle.abandon(account.id, payload.assessment_id))


def assessment_out(record: AssessmentRecord) -> AssessmentOut:
    """The candidate's view, field by field: the challenge without its answer key (BR-002)."""
    submission = record.submission
    return AssessmentOut(
        assessment_id=record.id,
        track=record.track,
        status=record.status,
        created_at=record.created_at,
        ended_at=record.ended_at,
        challenge=ChallengeOut(
            seed=record.challenge.seed,
            statement=record.challenge.statement,
            dataset_sql=record.challenge.dataset_sql,
        ),
        submission=None
        if submission is None
        else SubmissionOut(
            tests_passed=submission.tests.passed,
            tests_total=submission.tests.total,
            executions=submission.executions,
            stopped=submission.stopped,
            result=None if submission.visible is None else _result_out(submission.visible),
            submitted_at=submission.submitted_at,
        ),
        turns=tuple(turn_out(turn) for turn in record.turns),
        interview_finished=record.interview_ended_at is not None,
        report=None if record.report is None else report_out(record.report),
        feedback=None if record.feedback is None else feedback_out(record.feedback),
    )


def step_out(record: AssessmentRecord, question: StoredTurn | None) -> InterviewStepOut:
    return InterviewStepOut(
        assessment=assessment_out(record),
        question=None if question is None else turn_out(question),
        interview_finished=record.interview_ended_at is not None,
    )


def turn_out(turn: StoredTurn) -> TurnOut:
    return TurnOut(
        turn=turn.position,
        question=turn.question,
        citation=CitationOut(
            line_start=turn.citation.line_start,
            line_end=turn.citation.line_end,
            snippet=turn.citation.snippet,
        ),
        answer=turn.answer,
    )


def report_out(scores: ReportScores) -> ReportOut:
    return ReportOut(
        technical_score=scores.technical_score,
        reasoning_score=scores.reasoning_score,
        independence_score=scores.independence_score,
    )


def feedback_out(written: CandidateFeedback) -> FeedbackOut:
    def points(entries: tuple[FeedbackPoint, ...]) -> tuple[FeedbackPointOut, ...]:
        return tuple(FeedbackPointOut(text=entry.text, evidence=entry.evidence) for entry in entries)

    return FeedbackOut(
        strengths=points(written.strengths),
        mistakes=points(written.mistakes),
        improvements=points(written.improvements),
        recommendations=written.recommendations,
    )


def _result_out(outcome: QueryOutcome) -> QueryResultOut:
    if isinstance(outcome, QueryRows):
        return QueryResultOut(
            outcome="rows", columns=outcome.columns, rows=outcome.rows, truncated=outcome.truncated
        )
    return QueryResultOut(outcome="failed", failure=outcome.kind, message=outcome.message)
