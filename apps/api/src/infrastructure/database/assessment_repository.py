"""`AssessmentRepository` on SQLAlchemy (ADR 0003). Each method runs in its own transaction.

Every step write is one conditional statement whose WHERE carries the step's precondition (the status, the
column still empty): two concurrent requests cannot both write, a retry writes nothing, and nothing changes
once the assessment has ended. The JSON columns hold values this module wrote; they are parsed back with the
same adapters, and a value that does not parse fails loudly instead of becoming evidence.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import ColumnElement, CursorResult, delete, exists, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.dto.assessment import (
    AssessmentSummary,
    QuestionSource,
    StoredAssessment,
    StoredTurn,
    Submission,
)
from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.certificate_issue import AssessmentForCertificate
from src.application.services.feedback import CandidateFeedback
from src.domain.entities.report import Report
from src.domain.policies.assessment_start import PastAssessment
from src.domain.policies.certificate_eligibility import FinalScores
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.track import Track
from src.infrastructure.database.models import AssessmentRow, InterviewTurnRow
from src.utils.time import as_utc

_CHALLENGE = TypeAdapter(GeneratedChallenge)
_SUBMISSION = TypeAdapter(Submission)
_FEEDBACK = TypeAdapter(CandidateFeedback)
_FINISHED = [status.value for status in AssessmentStatus if status.is_finished]
_GRADED = (AssessmentStatus.PASSED.value, AssessmentStatus.NOT_PASSED.value)


class SqlAssessmentRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def history(self, account_id: UUID) -> list[PastAssessment]:
        columns = select(AssessmentRow.id, AssessmentRow.track, AssessmentRow.status, AssessmentRow.ended_at)
        async with self._sessions() as session:
            rows = (await session.execute(columns.where(AssessmentRow.account_id == account_id))).all()
        return [
            PastAssessment(
                id=row.id,
                track=Track(row.track),
                status=AssessmentStatus(row.status),
                ended_at=_utc(row.ended_at),
            )
            for row in rows
        ]

    async def summaries(self, account_id: UUID) -> list[AssessmentSummary]:
        columns = select(
            AssessmentRow.id,
            AssessmentRow.track,
            AssessmentRow.status,
            AssessmentRow.started_at,
            AssessmentRow.deadline,
            AssessmentRow.ended_at,
            AssessmentRow.graded_at,
        )
        query = columns.where(
            AssessmentRow.account_id == account_id,
            AssessmentRow.status != AssessmentStatus.GENERATING.value,
        ).order_by(AssessmentRow.started_at.desc(), AssessmentRow.id)
        async with self._sessions() as session:
            rows = (await session.execute(query)).all()
        return [
            AssessmentSummary(
                id=row.id,
                track=Track(row.track),
                status=AssessmentStatus(row.status),
                started_at=as_utc(row.started_at),
                deadline=_utc(row.deadline),
                ended_at=_utc(row.ended_at),
                has_report=row.graded_at is not None,
            )
            for row in rows
        ]

    async def reserve(
        self, assessment_id: UUID, account_id: UUID, track: Track, started_at: datetime
    ) -> bool:
        try:
            async with self._sessions.begin() as session:
                session.add(
                    AssessmentRow(
                        id=assessment_id,
                        account_id=account_id,
                        track=track.value,
                        status=AssessmentStatus.GENERATING.value,
                        started_at=started_at,
                    )
                )
        except IntegrityError:
            return False
        return True

    async def show_challenge(
        self, assessment_id: UUID, challenge: GeneratedChallenge, deadline: datetime
    ) -> bool:
        stored: dict[str, object] = _CHALLENGE.dump_python(challenge, mode="json")
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AssessmentRow)
                    .where(
                        AssessmentRow.id == assessment_id,
                        AssessmentRow.status == AssessmentStatus.GENERATING.value,
                    )
                    .values(status=AssessmentStatus.IN_PROGRESS.value, challenge=stored, deadline=deadline)
                ),
            )
        return result.rowcount == 1

    async def discard(self, assessment_id: UUID) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AssessmentRow).where(
                    AssessmentRow.id == assessment_id,
                    AssessmentRow.status == AssessmentStatus.GENERATING.value,
                )
            )

    async def close_stale(
        self, account_id: UUID, *, generating_before: datetime, overdue_before: datetime
    ) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AssessmentRow).where(
                    AssessmentRow.account_id == account_id,
                    AssessmentRow.status == AssessmentStatus.GENERATING.value,
                    AssessmentRow.started_at < generating_before,
                )
            )
            # Ended when its time ended, not when this was noticed: the waiting period counts from there.
            await session.execute(
                update(AssessmentRow)
                .where(
                    AssessmentRow.account_id == account_id,
                    AssessmentRow.status == AssessmentStatus.IN_PROGRESS.value,
                    AssessmentRow.deadline < overdue_before,
                    # A submission accepted within the grace whose tests still run keeps its lease: it is
                    # not closed under it. A lease that expired no longer protects it.
                    AssessmentRow.step_lease.is_(None)
                    | (AssessmentRow.step_lease_expires_at < overdue_before),
                )
                .values(status=AssessmentStatus.NOT_PASSED.value, ended_at=AssessmentRow.deadline)
            )

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> StoredAssessment | None:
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
        return _to_dto(row, turns)

    async def abandon(self, assessment_id: UUID, account_id: UUID, at: datetime) -> bool:
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AssessmentRow)
                    .where(
                        AssessmentRow.id == assessment_id,
                        AssessmentRow.account_id == account_id,
                        AssessmentRow.status.not_in(_FINISHED),
                    )
                    .values(status=AssessmentStatus.ABANDONED.value, ended_at=at)
                ),
            )
        return result.rowcount == 1

    async def record_submission(
        self, assessment_id: UUID, submission: Submission, *, ended_at: datetime | None
    ) -> bool:
        status = AssessmentStatus.SUBMITTED if ended_at is None else AssessmentStatus.NOT_PASSED
        return await self._update(
            assessment_id,
            AssessmentRow.status == AssessmentStatus.IN_PROGRESS.value,
            status=status.value,
            ended_at=ended_at,
            submission=_SUBMISSION.dump_python(submission, mode="json"),
            submitted_at=submission.submitted_at,
        )

    async def acquire_step(self, assessment_id: UUID, lease: UUID, now: datetime, until: datetime) -> bool:
        # One conditional UPDATE: of two concurrent requests, the database lets one take a free or expired
        # lease; the other changes no row.
        free = AssessmentRow.step_lease.is_(None) | (AssessmentRow.step_lease_expires_at <= now)
        return await self._update(assessment_id, free, step_lease=lease, step_lease_expires_at=until)

    async def release_step(self, assessment_id: UUID, lease: UUID) -> None:
        # Only the holder's own lease, and whatever the status: an abandon during the step must not keep it.
        await self._update(
            assessment_id, AssessmentRow.step_lease == lease, step_lease=None, step_lease_expires_at=None
        )

    async def add_turn(self, assessment_id: UUID, turn: StoredTurn, at: datetime) -> bool:
        # INSERT ... SELECT: stored only while the interview is open; the primary key refuses a second
        # question at the same position.
        open_interview = exists().where(
            AssessmentRow.id == assessment_id,
            AssessmentRow.status.in_((AssessmentStatus.SUBMITTED.value, AssessmentStatus.INTERVIEWING.value)),
        )
        citation = turn.citation
        values: dict[str, object] = {
            "assessment_id": assessment_id,
            "position": turn.position,
            "question": turn.question,
            "source": turn.source.value,
            "part": turn.part,
            "line_start": citation.line_start if citation else None,
            "line_end": citation.line_end if citation else None,
            "snippet": citation.snippet if citation else None,
            "asked_at": at,
        }
        columns = InterviewTurnRow.__table__.c
        statement = insert(InterviewTurnRow).from_select(
            list(values),
            select(*(literal(value, type_=columns[name].type) for name, value in values.items())).where(
                open_interview
            ),
        )
        try:
            async with self._sessions.begin() as session:
                inserted = cast(CursorResult[tuple[()]], await session.execute(statement)).rowcount == 1
                if inserted:
                    await session.execute(
                        update(AssessmentRow)
                        .where(
                            AssessmentRow.id == assessment_id,
                            AssessmentRow.status == AssessmentStatus.SUBMITTED.value,
                        )
                        .values(status=AssessmentStatus.INTERVIEWING.value)
                    )
        except IntegrityError:
            return False
        return inserted

    async def record_answer(self, assessment_id: UUID, position: int, answer: str, at: datetime) -> bool:
        interviewing = exists().where(
            AssessmentRow.id == assessment_id,
            AssessmentRow.status == AssessmentStatus.INTERVIEWING.value,
        )
        statement = (
            update(InterviewTurnRow)
            .where(
                InterviewTurnRow.assessment_id == assessment_id,
                InterviewTurnRow.position == position,
                InterviewTurnRow.answer.is_(None),
                interviewing,
            )
            .values(answer=answer, answered_at=at)
        )
        async with self._sessions.begin() as session:
            result = cast(CursorResult[tuple[()]], await session.execute(statement))
        return result.rowcount == 1

    async def end_interview(self, assessment_id: UUID, at: datetime) -> bool:
        return await self._update(
            assessment_id,
            AssessmentRow.status == AssessmentStatus.INTERVIEWING.value,
            status=AssessmentStatus.PENDING.value,
            interview_ended_at=at,
        )

    async def record_grade(self, assessment_id: UUID, report: Report, at: datetime) -> bool:
        status = AssessmentStatus.PASSED if report.passed else AssessmentStatus.NOT_PASSED
        return await self._update(
            assessment_id,
            AssessmentRow.status == AssessmentStatus.PENDING.value,
            status=status.value,
            technical_score=report.technical,
            reasoning_score=report.reasoning,
            independence_score=report.independence,
            final_score=report.final,
            graded_at=at,
            ended_at=at,
        )

    async def record_feedback(self, assessment_id: UUID, feedback: CandidateFeedback, at: datetime) -> bool:
        return await self._update(
            assessment_id,
            AssessmentRow.status.in_(_GRADED)
            & AssessmentRow.graded_at.is_not(None)
            & AssessmentRow.feedback.is_(None),
            feedback=_FEEDBACK.dump_python(feedback, mode="json"),
            feedback_at=at,
        )

    async def _update(self, assessment_id: UUID, condition: ColumnElement[bool], **values: object) -> bool:
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AssessmentRow).where(AssessmentRow.id == assessment_id, condition).values(**values)
                ),
            )
        return result.rowcount == 1


class SqlCertificateAssessmentReader:
    """The certificate issue's `AssessmentReader` over the same `assessments` table (BR-008).

    Reads only the facts a certificate needs, scoped to the account in the query itself, so another account's
    assessment and an unknown id both answer None. The status and scores are the stored grade: nothing here
    decides a pass (BR-007's `grade()` did, when it was stored).
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentForCertificate | None:
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(
                        AssessmentRow.track,
                        AssessmentRow.status,
                        AssessmentRow.interview_ended_at,
                        AssessmentRow.technical_score,
                        AssessmentRow.reasoning_score,
                        AssessmentRow.independence_score,
                    ).where(AssessmentRow.id == assessment_id, AssessmentRow.account_id == account_id)
                )
            ).one_or_none()
        if row is None:
            return None
        scores = None
        if (
            row.technical_score is not None
            and row.reasoning_score is not None
            and row.independence_score is not None
        ):
            scores = FinalScores(
                technical=row.technical_score,
                reasoning=row.reasoning_score,
                independence=row.independence_score,
            )
        return AssessmentForCertificate(
            assessment_id=assessment_id,
            account_id=account_id,
            track=Track(row.track),
            status=AssessmentStatus(row.status),
            interview_finished=row.interview_ended_at is not None,
            final_scores=scores,
        )


def _utc(value: datetime | None) -> datetime | None:
    return as_utc(value) if value else None


def _to_dto(row: AssessmentRow, turns: Sequence[InterviewTurnRow]) -> StoredAssessment:
    return StoredAssessment(
        id=row.id,
        account_id=row.account_id,
        track=Track(row.track),
        status=AssessmentStatus(row.status),
        started_at=as_utc(row.started_at),
        deadline=_utc(row.deadline),
        ended_at=_utc(row.ended_at),
        challenge=None if row.challenge is None else _CHALLENGE.validate_python(row.challenge),
        submission=None if row.submission is None else _SUBMISSION.validate_python(row.submission),
        turns=tuple(_turn(turn) for turn in turns),
        interview_ended_at=_utc(row.interview_ended_at),
        report=_report(row),
        feedback=None if row.feedback is None else _FEEDBACK.validate_python(row.feedback),
    )


def _turn(row: InterviewTurnRow) -> StoredTurn:
    citation = None
    if row.line_start is not None and row.line_end is not None and row.snippet is not None:
        citation = CodeCitation(line_start=row.line_start, line_end=row.line_end, snippet=row.snippet)
    return StoredTurn(
        position=row.position,
        question=row.question,
        source=QuestionSource(row.source),
        part=row.part,
        citation=citation,
        answer=row.answer,
    )


def _report(row: AssessmentRow) -> Report | None:
    if (
        row.graded_at is None
        or row.technical_score is None
        or row.reasoning_score is None
        or row.independence_score is None
        or row.final_score is None
    ):
        return None
    return Report(
        technical=row.technical_score,
        reasoning=row.reasoning_score,
        independence=row.independence_score,
        final=row.final_score,
        passed=row.status == AssessmentStatus.PASSED.value,
    )
