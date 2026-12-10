"""BR-002 and BR-014 on stored data: how often an account saw each Blueprint, one open assessment per account.

The tables come from the models, as in every test (no migration exists yet); PostgreSQL itself is not checked.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from src.infrastructure.database.blueprint_use_repository import SqlBlueprintUseRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import AccountRow, AssessmentRow, Base, ChallengePartRow

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


async def _account(engine: AsyncEngine) -> uuid.UUID:
    account_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(AccountRow).values(
                id=account_id, email=f"{account_id}@example.com", password_hash="x", created_at=NOW
            )
        )
    return account_id


async def _assessment(
    engine: AsyncEngine, account_id: uuid.UUID, status: str, blueprints: tuple[str, ...] = ()
) -> None:
    assessment_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(AssessmentRow).values(
                id=assessment_id,
                account_id=account_id,
                track="data_engineer",
                status=status,
                seed="s",
                started_at=NOW,
            )
        )
        for part, blueprint_id in enumerate(blueprints, start=1):
            await connection.execute(
                insert(ChallengePartRow).values(
                    assessment_id=assessment_id,
                    part=part,
                    blueprint_id=blueprint_id,
                    blueprint_version=1,
                    content={},
                )
            )


async def test_counts_every_blueprint_the_account_was_given(engine: AsyncEngine) -> None:
    account_id = await _account(engine)
    await _assessment(engine, account_id, "not_passed", ("de-joins", "de-window-ties"))
    await _assessment(engine, account_id, "abandoned", ("de-joins", "de-window-nulls"))

    seen = await SqlBlueprintUseRepository(create_session_factory(engine)).seen_counts(account_id)

    assert seen == {"de-joins": 2, "de-window-ties": 1, "de-window-nulls": 1}


async def test_another_account_s_challenges_do_not_count(engine: AsyncEngine) -> None:
    mine, theirs = await _account(engine), await _account(engine)
    await _assessment(engine, theirs, "passed", ("de-joins", "de-window-ties"))

    assert await SqlBlueprintUseRepository(create_session_factory(engine)).seen_counts(mine) == {}


async def test_a_second_open_assessment_of_the_same_account_is_refused(engine: AsyncEngine) -> None:
    account_id = await _account(engine)
    await _assessment(engine, account_id, "in_progress")

    with pytest.raises(IntegrityError):
        await _assessment(engine, account_id, "awaiting_grade")


@pytest.mark.parametrize("finished", ["passed", "not_passed", "abandoned"])
async def test_a_finished_assessment_does_not_block_a_new_one(engine: AsyncEngine, finished: str) -> None:
    account_id = await _account(engine)
    await _assessment(engine, account_id, finished)

    await _assessment(engine, account_id, "in_progress")


async def test_another_account_can_have_its_own_open_assessment(engine: AsyncEngine) -> None:
    await _assessment(engine, await _account(engine), "in_progress")

    await _assessment(engine, await _account(engine), "in_progress")
