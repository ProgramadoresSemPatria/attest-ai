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
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, exists, func, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.dto.assessment import (
    AssessmentRecord,
    NewAssessment,
    PartSubmission,
    StoredTurn,
    Submission,
)
from src.application.dto.challenge import (
    Cell,
    ChallengePart,
    ExecutionFailure,
    GeneratedChallenge,
    HiddenDataset,
    QueryFailed,
    QueryOutcome,
    QueryRows,
    SourceFile,
    SqlPartContent,
    TableColumn,
    TableData,
    TypeScriptPartContent,
)
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.ports.certificate_issue import AssessmentForCertificate
from src.application.services.feedback import CandidateFeedback, FeedbackProposal
from src.domain.exceptions.assessment import AssessmentInProgress
from src.domain.policies.certificate_eligibility import FinalScores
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


class _Column(_Stored):
    name: str
    sql_type: str


class _Table(_Stored):
    name: str
    columns: tuple[_Column, ...]
    rows: tuple[tuple[str | None, ...], ...]


class _Hidden(_Stored):
    edge_case: str
    tables: tuple[_Table, ...]


class _SqlContent(_Stored):
    kind: Literal["sql"]
    visible_tables: tuple[_Table, ...]
    hidden_datasets: tuple[_Hidden, ...]


class _File(_Stored):
    path: str
    content: str


class _TsContent(_Stored):
    kind: Literal["typescript"]
    files: tuple[_File, ...]
    visible_tests: tuple[_File, ...]
    hidden_tests: tuple[_File, ...]


class _Part(_Stored):
    statement: str
    starter_code: str
    expected_solution: str
    prepared_questions: tuple[str, ...]
    content: Annotated[_SqlContent | _TsContent, Field(discriminator="kind")]


class _Parts(_Stored):
    parts: tuple[_Part, ...]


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


class _PartSubmission(_Stored):
    code: str
    passed: int
    total: int
    visible: Annotated[_Rows | _Failed, Field(discriminator="outcome")] | None
    stopped: ExecutionFailure | None


class _Submission(_Stored):
    parts: tuple[_PartSubmission, ...]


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
            scenario=challenge.scenario,
            challenge_parts=_parts_json(challenge.parts),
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
            submission_parts=_submission_json(submission),
            telemetry=None if submission.telemetry is None else _telemetry_json(submission.telemetry),
            tests_passed=submission.tests.passed,
            tests_total=submission.tests.total,
            executions=submission.executions,
            submitted_at=submission.submitted_at,
        )

    async def acquire_step(self, assessment_id: UUID, lease: UUID, now: datetime, until: datetime) -> bool:
        # One conditional UPDATE: of two concurrent requests, the database lets one take a free or expired
        # lease; the other changes no row.
        free = (AssessmentRow.step_lease.is_(None)) | (AssessmentRow.step_lease_expires_at <= now)
        return await self._update(assessment_id, [free], step_lease=lease, step_lease_expires_at=until)

    async def release_step(self, assessment_id: UUID, lease: UUID) -> None:
        # Only the holder's own lease, and whatever the status: an abandon during the step must not keep it.
        statement = (
            update(AssessmentRow)
            .where(AssessmentRow.id == assessment_id, AssessmentRow.step_lease == lease)
            .values(step_lease=None, step_lease_expires_at=None)
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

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


def _outcome_json(outcome: QueryOutcome) -> _Rows | _Failed:
    if isinstance(outcome, QueryRows):
        return _Rows(outcome="rows", columns=outcome.columns, rows=outcome.rows, truncated=outcome.truncated)
    return _Failed(outcome="failed", kind=outcome.kind, message=outcome.message)


def _outcome(stored: _Rows | _Failed) -> QueryOutcome:
    if isinstance(stored, _Rows):
        return QueryRows(columns=stored.columns, rows=stored.rows, truncated=stored.truncated)
    return QueryFailed(kind=stored.kind, message=stored.message)


def _submission_json(submission: Submission) -> str:
    return _Submission(
        parts=tuple(
            _PartSubmission(
                code=part.code,
                passed=part.tests.passed,
                total=part.tests.total,
                visible=None if part.visible is None else _outcome_json(part.visible),
                stopped=part.stopped,
            )
            for part in submission.parts
        )
    ).model_dump_json()


def _submission(row: AssessmentRow) -> Submission | None:
    if row.submitted_at is None or row.submission_parts is None:
        return None
    if row.executions is None:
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
    stored = _Submission.model_validate_json(row.submission_parts)
    return Submission(
        parts=tuple(
            PartSubmission(
                code=part.code,
                tests=TestOutcome(passed=part.passed, total=part.total),
                visible=None if part.visible is None else _outcome(part.visible),
                stopped=part.stopped,
            )
            for part in stored.parts
        ),
        telemetry=telemetry,
        executions=row.executions,
        submitted_at=as_utc(row.submitted_at),
    )


def _table_json(table: TableData) -> _Table:
    return _Table(
        name=table.name,
        columns=tuple(_Column(name=column.name, sql_type=column.sql_type) for column in table.columns),
        rows=table.rows,
    )


def _table(stored: _Table) -> TableData:
    return TableData(
        name=stored.name,
        columns=tuple(TableColumn(name=column.name, sql_type=column.sql_type) for column in stored.columns),
        rows=stored.rows,
    )


def _content_json(content: SqlPartContent | TypeScriptPartContent) -> _SqlContent | _TsContent:
    if isinstance(content, SqlPartContent):
        return _SqlContent(
            kind="sql",
            visible_tables=tuple(_table_json(table) for table in content.visible_tables),
            hidden_datasets=tuple(
                _Hidden(edge_case=dataset.edge_case, tables=tuple(_table_json(t) for t in dataset.tables))
                for dataset in content.hidden_datasets
            ),
        )
    return _TsContent(
        kind="typescript",
        files=tuple(_File(path=f.path, content=f.content) for f in content.files),
        visible_tests=tuple(_File(path=f.path, content=f.content) for f in content.visible_tests),
        hidden_tests=tuple(_File(path=f.path, content=f.content) for f in content.hidden_tests),
    )


def _content(stored: _SqlContent | _TsContent) -> SqlPartContent | TypeScriptPartContent:
    if isinstance(stored, _SqlContent):
        return SqlPartContent(
            visible_tables=tuple(_table(table) for table in stored.visible_tables),
            hidden_datasets=tuple(
                HiddenDataset(edge_case=dataset.edge_case, tables=tuple(_table(t) for t in dataset.tables))
                for dataset in stored.hidden_datasets
            ),
        )
    return TypeScriptPartContent(
        files=tuple(SourceFile(path=f.path, content=f.content) for f in stored.files),
        visible_tests=tuple(SourceFile(path=f.path, content=f.content) for f in stored.visible_tests),
        hidden_tests=tuple(SourceFile(path=f.path, content=f.content) for f in stored.hidden_tests),
    )


def _parts_json(parts: tuple[ChallengePart, ...]) -> str:
    return _Parts(
        parts=tuple(
            _Part(
                statement=part.statement,
                starter_code=part.starter_code,
                expected_solution=part.expected_solution,
                prepared_questions=part.prepared_questions,
                content=_content_json(part.content),
            )
            for part in parts
        )
    ).model_dump_json()


def _parts(text: str) -> tuple[ChallengePart, ...]:
    return tuple(
        ChallengePart(
            statement=part.statement,
            starter_code=part.starter_code,
            expected_solution=part.expected_solution,
            prepared_questions=part.prepared_questions,
            content=_content(part.content),
        )
        for part in _Parts.model_validate_json(text).parts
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
            track=Track(row.track),
            seed=row.seed,
            scenario=row.scenario,
            parts=_parts(row.challenge_parts),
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


class SqlCertificateAssessmentReader:
    """The certificate issue's `AssessmentReader` over the same `assessments` table (BR-008).

    Reads only the facts a certificate needs, scoped to the account in the query itself, so another account's
    assessment and an unknown id both answer None. The status is the stored one: nothing here decides a pass
    (D-03). Until a pass decision is stored, every assessment answers as in progress or not passed, and the
    eligibility policy refuses it.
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
        if None not in (row.technical_score, row.reasoning_score, row.independence_score):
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
