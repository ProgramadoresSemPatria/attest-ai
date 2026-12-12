"""`AssessmentStore` on SQLAlchemy (ADR 0003). Each method runs in its own transaction.

Every read filters by the account in the query itself, so another account's assessment is never loaded. Every
write is one conditional statement whose WHERE carries the step's precondition (still in progress, the column
still empty, the previous step done): two concurrent requests cannot both write, a retry writes nothing, and
nothing changes once the assessment has finished. The caller reads back what is stored.

The text columns hold JSON this module wrote; it is parsed back with strict schemas, and a value that does not
parse fails loudly instead of becoming evidence.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, exists, func, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.dto.assessment import AssessmentRecord, NewAssessment, StoredTurn, Submission
from src.application.dto.challenge import (
    Cell,
    ExecutionFailure,
    GeneratedChallenge,
    QueryFailed,
    QueryOutcome,
    QueryRows,
)
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.services.feedback import CandidateFeedback, FeedbackProposal
from src.domain.exceptions.assessment import AssessmentInProgress
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track
from src.infrastructure.database.models import AssessmentRow, InterviewTurnRow
from src.utils.time import as_utc

_IN_PROGRESS = AssessmentStatus.IN_PROGRESS.value
_NOT_PASSED = (AssessmentStatus.NOT_PASSED.value, AssessmentStatus.ABANDONED.value)


class _Stored(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class _HiddenCases(_Stored):
    cases: tuple[str, ...]


class _Telemetry(_Stored):
    paste_count: int
    pasted_snippets: tuple[str, ...]
    tab_switches: int
    time_spent_seconds: int


class _Rows(_Stored):
    outcome: Literal["rows"]
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    truncated: bool


class _Failed(_Stored):
    outcome: Literal["failed"]
    kind: ExecutionFailure
    message: str | None


class _Visible(_Stored):
    result: _Rows | _Failed


class SqlAssessmentStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, assessment: NewAssessment) -> None:
        challenge = assessment.challenge
        row = AssessmentRow(
            id=assessment.id,
            account_id=assessment.account_id,
            track=assessment.track.value,
            status=_IN_PROGRESS,
            created_at=assessment.created_at,
            ended_at=None,
            seed=challenge.seed,
            statement=challenge.statement,
            dataset_sql=challenge.dataset_sql,
            expected_solution=challenge.expected_solution,
            hidden_cases=_HiddenCases(cases=challenge.hidden_cases).model_dump_json(),
        )
        try:
            async with self._sessions.begin() as session:
                session.add(row)
        except IntegrityError:
            winner = None
        else:
            return
        # Outside the except block: no database error (its text quotes stored values) is chained to ours.
        winner = await self.in_progress(assessment.account_id)
        if winner is None:
            raise RuntimeError("assessment not stored: a constraint refused it")
        raise AssessmentInProgress(winner)

    async def in_progress(self, account_id: UUID) -> UUID | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(AssessmentRow.id).where(
                    AssessmentRow.account_id == account_id, AssessmentRow.status == _IN_PROGRESS
                )
            )

    async def last_not_passed_end(self, account_id: UUID, track: Track) -> datetime | None:
        async with self._sessions() as session:
            ended = await session.scalar(
                select(func.max(AssessmentRow.ended_at)).where(
                    AssessmentRow.account_id == account_id,
                    AssessmentRow.track == track.value,
                    AssessmentRow.status.in_(_NOT_PASSED),
                )
            )
        return None if ended is None else as_utc(ended)

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentRecord | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(AssessmentRow).where(
                    AssessmentRow.id == assessment_id, AssessmentRow.account_id == account_id
                )
            )
            if row is None:
                return None
            turns = (
                await session.scalars(
                    select(InterviewTurnRow)
                    .where(InterviewTurnRow.assessment_id == assessment_id)
                    .order_by(InterviewTurnRow.position)
                )
            ).all()
        return _record(row, turns)

    async def record_submission(self, assessment_id: UUID, submission: Submission) -> bool:
        return await self._update(
            assessment_id,
            [AssessmentRow.submitted_at.is_(None)],
            submitted_code=submission.code,
            telemetry=None if submission.telemetry is None else _telemetry_json(submission.telemetry),
            tests_passed=submission.tests.passed,
            tests_total=submission.tests.total,
            executions=submission.executions,
            visible_result=None if submission.visible is None else _visible_json(submission.visible),
            execution_stopped=None if submission.stopped is None else submission.stopped.value,
            submitted_at=submission.submitted_at,
        )

    async def add_turn(self, assessment_id: UUID, turn: StoredTurn, at: datetime) -> bool:
        # INSERT ... SELECT: the question is stored only while the interview is open on an assessment in
        # progress; the primary key refuses a second question at the same position.
        open_interview = exists().where(
            AssessmentRow.id == assessment_id,
            AssessmentRow.status == _IN_PROGRESS,
            AssessmentRow.submitted_at.is_not(None),
            AssessmentRow.interview_ended_at.is_(None),
        )
        values = {
            "assessment_id": assessment_id,
            "position": turn.position,
            "question": turn.question,
            "line_start": turn.citation.line_start,
            "line_end": turn.citation.line_end,
            "snippet": turn.citation.snippet,
            "asked_at": at,
        }
        statement = insert(InterviewTurnRow).from_select(
            list(values),
            select(
                *(
                    literal(value, type_=InterviewTurnRow.__table__.c[name].type)
                    for name, value in values.items()
                )
            ).where(open_interview),
        )
        try:
            async with self._sessions.begin() as session:
                result = await session.execute(statement)
        except IntegrityError:
            return False
        return bool(result.rowcount)  # type: ignore[attr-defined]  # a DML result has rowcount

    async def record_answer(self, assessment_id: UUID, position: int, answer: str, at: datetime) -> bool:
        open_interview = exists().where(
            AssessmentRow.id == assessment_id,
            AssessmentRow.status == _IN_PROGRESS,
            AssessmentRow.interview_ended_at.is_(None),
        )
        statement = (
            update(InterviewTurnRow)
            .where(
                InterviewTurnRow.assessment_id == assessment_id,
                InterviewTurnRow.position == position,
                InterviewTurnRow.answer.is_(None),
                open_interview,
            )
            .values(answer=answer, answered_at=at)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
        return bool(result.rowcount)  # type: ignore[attr-defined]  # a DML result has rowcount

    async def end_interview(self, assessment_id: UUID, at: datetime) -> bool:
        return await self._update(
            assessment_id,
            [AssessmentRow.submitted_at.is_not(None), AssessmentRow.interview_ended_at.is_(None)],
            interview_ended_at=at,
        )

    async def record_report(self, assessment_id: UUID, scores: ReportScores, at: datetime) -> bool:
        return await self._update(
            assessment_id,
            [AssessmentRow.interview_ended_at.is_not(None), AssessmentRow.technical_score.is_(None)],
            technical_score=scores.technical_score,
            reasoning_score=scores.reasoning_score,
            independence_score=scores.independence_score,
            reported_at=at,
        )

    async def record_feedback(self, assessment_id: UUID, feedback: CandidateFeedback, at: datetime) -> bool:
        stored = FeedbackProposal(
            strengths=feedback.strengths,
            mistakes=feedback.mistakes,
            improvements=feedback.improvements,
            recommendations=feedback.recommendations,
        )
        return await self._update(
            assessment_id,
            [AssessmentRow.technical_score.is_not(None), AssessmentRow.feedback.is_(None)],
            feedback=stored.model_dump_json(),
            feedback_at=at,
        )

    async def abandon(self, assessment_id: UUID, at: datetime) -> bool:
        return await self._update(assessment_id, [], status=AssessmentStatus.ABANDONED.value, ended_at=at)

    async def _update(
        self, assessment_id: UUID, conditions: list[ColumnElement[bool]], **values: object
    ) -> bool:
        statement = (
            update(AssessmentRow)
            .where(AssessmentRow.id == assessment_id, AssessmentRow.status == _IN_PROGRESS, *conditions)
            .values(**values)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
        return bool(result.rowcount)  # type: ignore[attr-defined]  # a DML result has rowcount


def _telemetry_json(telemetry: TelemetryEvidence) -> str:
    return _Telemetry(
        paste_count=telemetry.paste_count,
        pasted_snippets=telemetry.pasted_snippets,
        tab_switches=telemetry.tab_switches,
        time_spent_seconds=telemetry.time_spent_seconds,
    ).model_dump_json()


def _visible_json(outcome: QueryOutcome) -> str:
    if isinstance(outcome, QueryRows):
        result: _Rows | _Failed = _Rows(
            outcome="rows", columns=outcome.columns, rows=outcome.rows, truncated=outcome.truncated
        )
    else:
        result = _Failed(outcome="failed", kind=outcome.kind, message=outcome.message)
    return _Visible(result=result).model_dump_json()


def _visible(text: str) -> QueryOutcome:
    result = _Visible.model_validate_json(text).result
    if isinstance(result, _Rows):
        return QueryRows(columns=result.columns, rows=result.rows, truncated=result.truncated)
    return QueryFailed(kind=result.kind, message=result.message)


def _submission(row: AssessmentRow) -> Submission | None:
    if row.submitted_at is None or row.submitted_code is None:
        return None
    if row.tests_passed is None or row.tests_total is None or row.executions is None:
        raise ValueError("stored submission is incomplete")
    telemetry = None
    if row.telemetry is not None:
        parsed = _Telemetry.model_validate_json(row.telemetry)
        telemetry = TelemetryEvidence(
            paste_count=parsed.paste_count,
            pasted_snippets=parsed.pasted_snippets,
            tab_switches=parsed.tab_switches,
            time_spent_seconds=parsed.time_spent_seconds,
        )
    return Submission(
        code=row.submitted_code,
        telemetry=telemetry,
        tests=TestOutcome(passed=row.tests_passed, total=row.tests_total),
        executions=row.executions,
        visible=None if row.visible_result is None else _visible(row.visible_result),
        stopped=None if row.execution_stopped is None else ExecutionFailure(row.execution_stopped),
        submitted_at=as_utc(row.submitted_at),
    )


def _report(row: AssessmentRow) -> ReportScores | None:
    if row.technical_score is None or row.reasoning_score is None or row.independence_score is None:
        return None
    return ReportScores(
        technical_score=row.technical_score,
        reasoning_score=row.reasoning_score,
        independence_score=row.independence_score,
    )


def _feedback(row: AssessmentRow) -> CandidateFeedback | None:
    if row.feedback is None:
        return None
    parsed = FeedbackProposal.model_validate_json(row.feedback)
    return CandidateFeedback(
        strengths=parsed.strengths,
        mistakes=parsed.mistakes,
        improvements=parsed.improvements,
        recommendations=parsed.recommendations,
    )


def _record(row: AssessmentRow, turns: Sequence[InterviewTurnRow]) -> AssessmentRecord:
    return AssessmentRecord(
        id=row.id,
        account_id=row.account_id,
        track=Track(row.track),
        status=AssessmentStatus(row.status),
        created_at=as_utc(row.created_at),
        ended_at=None if row.ended_at is None else as_utc(row.ended_at),
        challenge=GeneratedChallenge(
            seed=row.seed,
            statement=row.statement,
            dataset_sql=row.dataset_sql,
            expected_solution=row.expected_solution,
            hidden_cases=_HiddenCases.model_validate_json(row.hidden_cases).cases,
        ),
        submission=_submission(row),
        turns=tuple(
            StoredTurn(
                position=turn.position,
                question=turn.question,
                citation=CodeCitation(
                    line_start=turn.line_start, line_end=turn.line_end, snippet=turn.snippet
                ),
                answer=turn.answer,
            )
            for turn in turns
        ),
        interview_ended_at=None if row.interview_ended_at is None else as_utc(row.interview_ended_at),
        report=_report(row),
        feedback=_feedback(row),
    )
