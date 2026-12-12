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
from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.dto.assessment import NewAssessment, StoredTurn, Submission
from src.application.dto.challenge import ExecutionFailure, GeneratedChallenge, QueryRows
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.services.feedback import CandidateFeedback, FeedbackPoint
from src.domain.exceptions.assessment import AssessmentInProgress
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track
from src.infrastructure.database.assessment_repository import SqlAssessmentStore
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AccountRow, Base
from tests.assessment_fakes import CORRECT_SOLUTION, DATASET_SQL, EXPECTED_SOLUTION, HIDDEN_CASE, STATEMENT
from tests.disposable_postgres import disposable_database

pytestmark = pytest.mark.anyio

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
POSTGRES = pytest.param(
    "postgres", marks=pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")
)
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
CHALLENGE = GeneratedChallenge(
    seed=4242,
    statement=STATEMENT,
    dataset_sql=DATASET_SQL,
    expected_solution=EXPECTED_SOLUTION,
    hidden_cases=(HIDDEN_CASE,),
)
SCORES = ReportScores(technical_score=70, reasoning_score=65, independence_score=80)
POINT = FeedbackPoint(text="The filter is placed before the sum.", evidence="keeps refunds out")
FEEDBACK = CandidateFeedback(
    strengths=(POINT,), mistakes=(POINT,), improvements=(POINT,), recommendations=("Study NULL handling.",)
)


def submission(code: str = CORRECT_SOLUTION) -> Submission:
    return Submission(
        code=code,
        telemetry=TelemetryEvidence(
            paste_count=1, pasted_snippets=("sum(amount)",), tab_switches=2, time_spent_seconds=600
        ),
        tests=TestOutcome(passed=2, total=2),
        executions=1,
        visible=QueryRows(columns=("customer_id", "total"), rows=((1, 10.0), (2, 7.5)), truncated=False),
        stopped=None,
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
    stopped = Submission(
        code="SELECT 1",
        telemetry=None,
        tests=TestOutcome(passed=0, total=2),
        executions=1,
        visible=None,
        stopped=ExecutionFailure.TIME_LIMIT,
        submitted_at=NOW,
    )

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
