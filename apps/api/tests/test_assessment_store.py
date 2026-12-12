"""`SqlAssessmentStore`: ownership, one assessment in progress per account, and write-once steps.

Each test runs on SQLite in memory (foreign keys on), and again on PostgreSQL when `ATTEST_TEST_POSTGRES_URL`
names a local server (a database created for the test and dropped after it, `tests.disposable_postgres`).
"""

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.dto.assessment import NewAssessment, PartSubmission, StoredTurn, Submission
from src.application.dto.challenge import ExecutionFailure, QueryRows
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.services.feedback import CandidateFeedback, FeedbackPoint
from src.domain.exceptions.assessment import AssessmentInProgress
from src.domain.policies.certificate_eligibility import FinalScores
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track
from src.infrastructure.database.assessment_repository import (
    SqlAssessmentStore,
    SqlCertificateAssessmentReader,
)
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AccountRow, AssessmentRow, Base, CertificateRow
from tests.assessment_fakes import CORRECT_SOLUTION, CORRECT_SOLUTION_2, challenge
from tests.disposable_postgres import disposable_database

pytestmark = pytest.mark.anyio

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
POSTGRES = pytest.param(
    "postgres", marks=pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")
)
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
CHALLENGE = challenge(seed=4242)
SCORES = ReportScores(technical_score=70, reasoning_score=65, independence_score=80)
POINT = FeedbackPoint(text="The filter is placed before the sum.", evidence="keeps refunds out")
FEEDBACK = CandidateFeedback(
    strengths=(POINT,), mistakes=(POINT,), improvements=(POINT,), recommendations=("Study NULL handling.",)
)


def submission(code: str = CORRECT_SOLUTION) -> Submission:
    return Submission(
        parts=(
            PartSubmission(
                code=code,
                tests=TestOutcome(passed=2, total=2),
                visible=QueryRows(
                    columns=("customer_id", "total"), rows=((1, 10.0), (2, 7.5)), truncated=False
                ),
                stopped=None,
            ),
            PartSubmission(
                code=CORRECT_SOLUTION_2,
                tests=TestOutcome(passed=1, total=2),
                visible=QueryRows(columns=("customer_id", "n"), rows=((1, 1), (2, 1)), truncated=False),
                stopped=None,
            ),
        ),
        telemetry=TelemetryEvidence(
            paste_count=1, pasted_snippets=("sum(amount)",), tab_switches=2, time_spent_seconds=600
        ),
        executions=1,
        submitted_at=NOW,
    )


def turn(position: int, answer: str | None = None) -> StoredTurn:
    return StoredTurn(
        position=position,
        question=f"Question {position}?",
        citation=CodeCitation(line_start=3, line_end=3, snippet="status = 'paid'"),
        answer=answer,
    )


async def _sqlite() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool, hide_parameters=True)

    @event.listens_for(engine.sync_engine, "connect")
    def _foreign_keys(connection: DBAPIConnection, _: object) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    try:
        yield engine
    finally:
        await engine.dispose()


async def _postgres() -> AsyncIterator[AsyncEngine]:
    async with disposable_database(POSTGRES_URL) as url:
        engine = create_engine(url.render_as_string(hide_password=False))
        try:
            yield engine
        finally:
            await engine.dispose()


@pytest.fixture(params=["sqlite", POSTGRES])
async def engine(request: pytest.FixtureRequest) -> AsyncIterator[AsyncEngine]:
    source = _sqlite() if request.param == "sqlite" else _postgres()
    async for created in source:
        async with created.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield created


@pytest.fixture
def store(engine: AsyncEngine) -> SqlAssessmentStore:
    return SqlAssessmentStore(create_session_factory(engine))


async def new_account(engine: AsyncEngine) -> UUID:
    account_id = uuid4()
    async with create_session_factory(engine).begin() as session:
        session.add(
            AccountRow(id=account_id, email=f"{account_id}@example.com", password_hash="x", created_at=NOW)
        )
    return account_id


async def started(store: SqlAssessmentStore, account_id: UUID) -> UUID:
    assessment_id = uuid4()
    await store.create(
        NewAssessment(
            id=assessment_id,
            account_id=account_id,
            track=Track.DATA_ENGINEER,
            challenge=CHALLENGE,
            created_at=NOW,
        )
    )
    return assessment_id


async def test_an_assessment_reads_back_whole_and_only_for_its_account(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    owner, other = await new_account(engine), await new_account(engine)
    assessment_id = await started(store, owner)

    record = await store.get_owned(assessment_id, owner)

    assert record is not None
    assert record.status is AssessmentStatus.IN_PROGRESS
    assert record.challenge == CHALLENGE  # the answer key is kept, for the server only
    assert record.created_at == NOW
    assert (record.submission, record.turns, record.report, record.feedback) == (None, (), None, None)
    assert await store.get_owned(assessment_id, other) is None
    assert await store.get_owned(uuid4(), owner) is None
    assert await store.in_progress(owner) == assessment_id


async def test_br014_the_database_refuses_a_second_assessment_in_progress(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    first = await started(store, account_id)

    with pytest.raises(AssessmentInProgress) as refused:
        await started(store, account_id)

    assert refused.value.assessment_id == first
    await store.abandon(first, NOW)
    assert await started(store, account_id) != first  # finished: a new one may start


@pytest.mark.parametrize("engine", [POSTGRES], indirect=True)
async def test_br014_two_concurrent_starts_create_one(engine: AsyncEngine, store: SqlAssessmentStore) -> None:
    account_id = await new_account(engine)

    results = await asyncio.gather(
        started(store, account_id), started(store, account_id), return_exceptions=True
    )

    winners = [result for result in results if isinstance(result, UUID)]
    losers = [result for result in results if isinstance(result, AssessmentInProgress)]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0].assessment_id == winners[0]


async def test_each_step_is_written_once_and_read_back(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)

    assert not await store.add_turn(assessment_id, turn(1), NOW)  # no question before the submission
    assert await store.record_submission(assessment_id, submission())
    assert not await store.record_submission(assessment_id, submission("SELECT 1"))
    assert await store.add_turn(assessment_id, turn(1), NOW)
    assert not await store.add_turn(assessment_id, turn(1), NOW)  # the position is taken
    assert await store.record_answer(assessment_id, 1, "First answer.", NOW)
    assert not await store.record_answer(assessment_id, 1, "Another answer.", NOW)
    assert not await store.record_report(assessment_id, SCORES, NOW)  # the interview has not ended
    assert await store.add_turn(assessment_id, turn(2), NOW)
    assert await store.record_answer(assessment_id, 2, "Second answer.", NOW)
    assert not await store.add_turn(assessment_id, turn(4), NOW)  # the CHECK caps the interview at 3
    assert not await store.record_feedback(assessment_id, FEEDBACK, NOW)  # no report yet
    assert await store.end_interview(assessment_id, NOW)
    assert not await store.end_interview(assessment_id, NOW + timedelta(minutes=1))
    assert not await store.add_turn(assessment_id, turn(3), NOW)  # the interview has ended
    assert await store.record_report(assessment_id, SCORES, NOW)
    assert not await store.record_report(
        assessment_id, ReportScores(technical_score=100, reasoning_score=100, independence_score=100), NOW
    )
    assert await store.record_feedback(assessment_id, FEEDBACK, NOW)
    assert not await store.record_feedback(assessment_id, FEEDBACK, NOW)

    record = await store.get_owned(assessment_id, account_id)
    assert record is not None
    assert record.submission == submission()
    assert [(t.position, t.answer) for t in record.turns] == [(1, "First answer."), (2, "Second answer.")]
    assert record.turns[0].citation == CodeCitation(line_start=3, line_end=3, snippet="status = 'paid'")
    assert record.interview_ended_at == NOW
    assert record.report == SCORES
    assert record.feedback == FEEDBACK
    assert record.open_turn is None


async def test_a_stopped_run_is_stored_with_no_result(engine: AsyncEngine, store: SqlAssessmentStore) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)
    stopped_part = PartSubmission(
        code="SELECT 1",
        tests=TestOutcome(passed=0, total=2),
        visible=None,
        stopped=ExecutionFailure.TIME_LIMIT,
    )
    stopped = Submission(parts=(stopped_part, stopped_part), telemetry=None, executions=1, submitted_at=NOW)

    await store.record_submission(assessment_id, stopped)

    record = await store.get_owned(assessment_id, account_id)
    assert record is not None
    assert record.submission == stopped


async def test_br014_an_abandoned_assessment_never_changes_again(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)
    await store.record_submission(assessment_id, submission())
    await store.add_turn(assessment_id, turn(1), NOW)

    assert await store.abandon(assessment_id, NOW)
    assert not await store.abandon(assessment_id, NOW + timedelta(days=1))
    assert not await store.record_answer(assessment_id, 1, "Too late.", NOW)
    assert not await store.add_turn(assessment_id, turn(2), NOW)
    assert not await store.end_interview(assessment_id, NOW)

    record = await store.get_owned(assessment_id, account_id)
    assert record is not None
    assert (record.status, record.ended_at) == (AssessmentStatus.ABANDONED, NOW)
    assert record.turns[0].answer is None
    assert await store.in_progress(account_id) is None
    assert await store.last_not_passed_end(account_id, Track.DATA_ENGINEER) == NOW
    assert await store.last_not_passed_end(account_id, Track.AI_ENGINEER) is None


async def test_the_step_lease_is_held_by_one_request_until_released_or_expired(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)
    first, second = uuid4(), uuid4()
    until = NOW + timedelta(seconds=30)

    assert await store.acquire_step(assessment_id, first, NOW, until)
    assert not await store.acquire_step(assessment_id, second, NOW, until)
    await store.release_step(assessment_id, second)  # not its lease: nothing changes
    assert not await store.acquire_step(assessment_id, second, NOW + timedelta(seconds=29), until)
    # Expired: a holder that died blocks the step for at most the lease.
    assert await store.acquire_step(assessment_id, second, until, until + timedelta(seconds=30))
    await store.release_step(assessment_id, first)  # the first's lease is gone: nothing changes
    assert not await store.acquire_step(assessment_id, first, until, until + timedelta(seconds=30))
    await store.release_step(assessment_id, second)
    assert await store.acquire_step(assessment_id, first, until, until + timedelta(seconds=30))


async def test_no_lease_on_a_finished_assessment_and_an_abandon_frees_nothing_it_needs(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)
    lease = uuid4()
    assert await store.acquire_step(assessment_id, lease, NOW, NOW + timedelta(seconds=30))

    assert await store.abandon(assessment_id, NOW)  # an abandon never waits for the lease
    await store.release_step(assessment_id, lease)  # released whatever the status

    assert not await store.acquire_step(assessment_id, uuid4(), NOW, NOW + timedelta(seconds=30))
    async with create_session_factory(engine)() as session:
        row = await session.scalar(select(AssessmentRow).where(AssessmentRow.id == assessment_id))
    assert row is not None
    assert (row.step_lease, row.step_lease_expires_at) == (None, None)


async def test_many_concurrent_requests_one_lease(engine: AsyncEngine, store: SqlAssessmentStore) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)

    taken = await asyncio.gather(
        *(store.acquire_step(assessment_id, uuid4(), NOW, NOW + timedelta(seconds=30)) for _ in range(12))
    )

    assert taken.count(True) == 1


async def test_the_certificate_reader_answers_stored_facts_only_for_the_owner(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    reader = SqlCertificateAssessmentReader(create_session_factory(engine))
    owner, other = await new_account(engine), await new_account(engine)
    assessment_id = await started(store, owner)

    fresh = await reader.get_owned(assessment_id, owner)
    assert fresh is not None
    assert (fresh.status, fresh.interview_finished, fresh.final_scores) == (
        AssessmentStatus.IN_PROGRESS,
        False,
        None,
    )
    assert fresh.track is Track.DATA_ENGINEER
    assert await reader.get_owned(assessment_id, other) is None
    assert await reader.get_owned(uuid4(), owner) is None

    await store.record_submission(assessment_id, submission())
    await store.end_interview(assessment_id, NOW)
    await store.record_report(assessment_id, SCORES, NOW)
    reported = await reader.get_owned(assessment_id, owner)

    assert reported is not None
    # Nothing stores a pass yet (D-03): the status stays in progress, so the eligibility policy refuses it.
    assert reported.status is AssessmentStatus.IN_PROGRESS
    assert reported.interview_finished is True
    assert reported.final_scores == FinalScores(technical=70, reasoning=65, independence=80)


async def test_a_certificate_must_name_a_stored_assessment_which_then_cannot_be_deleted(
    engine: AsyncEngine, store: SqlAssessmentStore
) -> None:
    account_id = await new_account(engine)
    assessment_id = await started(store, account_id)

    def certificate(of: UUID, certificate_hash: str) -> CertificateRow:
        return CertificateRow(
            certificate_hash=certificate_hash,
            assessment_id=of,
            format="attest.certificate.v1",
            candidate_name="Ada Lovelace",
            track="data_engineer",
            technical_score=70,
            reasoning_score=65,
            independence_score=80,
            issued_at=NOW,
            salt=bytes(32),
        )

    sessions = create_session_factory(engine)
    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            session.add(certificate(uuid4(), "a" * 64))
    async with sessions.begin() as session:
        session.add(certificate(assessment_id, "b" * 64))
    with pytest.raises(IntegrityError):
        async with sessions.begin() as session:
            await session.execute(delete(AssessmentRow).where(AssessmentRow.id == assessment_id))
