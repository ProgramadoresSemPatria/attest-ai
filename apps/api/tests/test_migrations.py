"""The Alembic migrations on PostgreSQL: in order, matching the models, enforcing their rules, reversible.

Opt-in: runs only when `ATTEST_TEST_POSTGRES_URL` names a local server, each test in a database of its own
(`tests.disposable_postgres`). Everything else in the suite creates its tables from the models, so this is
the only check of the schema a real database gets from `alembic upgrade head`.
"""

import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from uuid import uuid4

import anyio
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.assessment import NewAssessment
from src.config import get_settings
from src.domain.exceptions.assessment import AssessmentInProgress
from src.domain.value_objects.track import Track
from src.infrastructure.database.assessment_repository import SqlAssessmentStore
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AccountRow, Base, CertificateRow
from tests.assessment_fakes import challenge
from tests.disposable_postgres import disposable_database

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        not os.environ.get("ATTEST_TEST_POSTGRES_URL"), reason="ATTEST_TEST_POSTGRES_URL is not set"
    ),
]

API_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
SEQUENCE = (
    ("0001_accounts", {"accounts"}),
    ("0002_assessments", {"accounts", "assessments", "interview_turns"}),
    ("0003_certificates", {"accounts", "assessments", "interview_turns", "certificates"}),
)


@pytest.fixture
def clear_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def database(monkeypatch: pytest.MonkeyPatch, clear_settings: None) -> AsyncIterator[str]:
    async with disposable_database(os.environ["ATTEST_TEST_POSTGRES_URL"]) as url:
        rendered = url.render_as_string(hide_password=False)
        # `migrations/env.py` reads the URL from the settings, which refuse prod without every secret.
        monkeypatch.setenv("DATABASE_URL", rendered)
        monkeypatch.setenv("ENVIRONMENT", "dev")
        yield rendered


def _config() -> Config:
    config = Config(os.path.join(API_ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(API_ROOT, "migrations"))
    return config


async def _alembic(action: str, revision: str) -> None:
    # env.py runs its own event loop: run it in a worker thread, away from the test's loop.
    run = command.upgrade if action == "upgrade" else command.downgrade
    await anyio.to_thread.run_sync(run, _config(), revision)


async def _tables(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
    return set(names) - {"alembic_version"}


def _differences(connection: Connection) -> list[object]:
    context = MigrationContext.configure(connection, opts={"compare_type": True})
    return list(compare_metadata(context, Base.metadata))


async def test_each_migration_adds_its_tables_in_order_and_head_matches_the_models(database: str) -> None:
    engine = create_engine(database)
    try:
        for revision, tables in SEQUENCE:
            await _alembic("upgrade", revision)
            assert await _tables(engine) == tables
        async with engine.connect() as connection:
            assert await connection.run_sync(_differences) == []
        await _alembic("downgrade", "base")
        assert await _tables(engine) == set()
        await _alembic("upgrade", "head")
        assert await _tables(engine) == SEQUENCE[-1][1]
    finally:
        await engine.dispose()


async def test_the_migrated_schema_enforces_one_assessment_in_progress_and_the_certificate_link(
    database: str,
) -> None:
    await _alembic("upgrade", "head")
    engine = create_engine(database)
    sessions = create_session_factory(engine)
    store = SqlAssessmentStore(sessions)
    account_id = uuid4()
    try:
        async with sessions.begin() as session:
            session.add(AccountRow(id=account_id, email="a@example.com", password_hash="x", created_at=NOW))

        def new() -> NewAssessment:
            return NewAssessment(
                id=uuid4(),
                account_id=account_id,
                track=Track.DATA_ENGINEER,
                challenge=challenge(),
                created_at=NOW,
            )

        first = new()
        await store.create(first)
        with pytest.raises(AssessmentInProgress):
            await store.create(new())
        with pytest.raises(IntegrityError):
            async with sessions.begin() as session:
                session.add(
                    CertificateRow(
                        certificate_hash="c" * 64,
                        assessment_id=uuid4(),
                        format="attest.certificate.v1",
                        candidate_name="Ana Souza",
                        track="data_engineer",
                        technical_score=70,
                        reasoning_score=70,
                        independence_score=70,
                        issued_at=NOW,
                        salt=bytes(32),
                    )
                )
        record = await store.get_owned(first.id, account_id)
        assert record is not None
        assert record.challenge == challenge()
    finally:
        await engine.dispose()
