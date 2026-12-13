"""BR-002, ADR 0001: the AI writes the challenge; when it gives none that holds, Blueprints fill it."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from random import Random
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from src.application.dto.blueprint import Blueprint, BlueprintCatalog
from src.application.dto.challenge import ChallengePart, GeneratedChallenge
from src.application.ports.challenge import ChallengeGenerator
from src.application.ports.execution import ExecutionBusy
from src.application.services.blueprint_selection import fill_challenge
from src.application.services.challenge_fallback import BlueprintFallback
from src.application.services.sql_part_tests import ChallengeDefect
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.value_objects.track import Track
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from src.main import with_blueprints
from tests.conftest import Outbox, make_settings
from tests.support import error_code
from tests.test_blueprint import orders_fill
from tests.test_challenge_generation import (
    GENERATE,
    PART,
    BrokenGenerator,
    FakeGenerator,
    UnavailableGenerator,
    login,
)

pytestmark = pytest.mark.anyio

DATA = {"track": "data_engineer"}
EMPTY = BlueprintCatalog(blueprints=(), scenarios={})


def _without_points(rng: Random) -> ChallengePart:
    return replace(orders_fill(rng), answer_points=())


def _scenario(rng: Random) -> str:
    return f"Company {rng.randint(1, 1_000_000)}"


CATALOG = BlueprintCatalog(
    blueprints=tuple(
        Blueprint(blueprint_id=f"orders-{part}", track=Track.DATA_ENGINEER, part=part, fill=orders_fill)
        for part in (1, 2)
    ),
    scenarios={Track.DATA_ENGINEER: _scenario},
)


class SlowGenerator:
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        await asyncio.Event().wait()
        raise AssertionError("never set")


class Check:
    """Stands for `verify_challenge`: records each challenge and raises what the test asks for."""

    def __init__(self, *, ai: Exception | None = None, filled: Exception | None = None) -> None:
        self.ai = ai
        self.filled = filled
        self.seen: list[GeneratedChallenge] = []

    async def __call__(self, challenge: GeneratedChallenge) -> None:
        self.seen.append(challenge)
        error = self.filled if challenge.blueprint_ids else self.ai
        if error is not None:
            raise error


def fallback(
    ai: ChallengeGenerator | None,
    check: Callable[[GeneratedChallenge], Awaitable[None]] | None = None,
    *,
    catalog: BlueprintCatalog = CATALOG,
    ai_seconds: float = 5,
) -> BlueprintFallback:
    return BlueprintFallback(ai, catalog=catalog, verify=check or Check(), ai_seconds=ai_seconds)


# --- Which challenge is given ---------------------------------------------------------------------------


async def test_br002_the_ai_challenge_is_the_default() -> None:
    check = Check()
    challenge = await fallback(FakeGenerator(), check).generate_challenge(Track.DATA_ENGINEER)
    assert challenge.scenario == "Orders per day"
    assert challenge.blueprint_ids == ()
    assert check.seen == [challenge]


@pytest.mark.parametrize(
    ("ai", "check"),
    [
        (None, Check()),
        (UnavailableGenerator(), Check()),
        (SlowGenerator(), Check()),
        (FakeGenerator(), Check(ai=ChallengeDefect("starter already passes"))),
    ],
    ids=["no-provider", "providers-down", "over-the-time-limit", "fails-the-check"],
)
async def test_br002_without_an_ai_challenge_that_holds_blueprints_fill_it(
    ai: ChallengeGenerator | None, check: Check
) -> None:
    challenge = await fallback(ai, check, ai_seconds=0.05).generate_challenge(Track.DATA_ENGINEER)
    assert challenge.blueprint_ids == ("orders-1", "orders-2")
    assert challenge == fill_challenge(CATALOG, Track.DATA_ENGINEER, challenge.seed)
    assert check.seen[-1] == challenge  # a filled challenge is checked too


async def test_br002_the_time_limit_is_the_ai_call_alone_not_the_check() -> None:
    async def slow_check(_: GeneratedChallenge) -> None:
        await asyncio.sleep(0.1)

    challenge = await fallback(FakeGenerator(), slow_check, ai_seconds=0.05).generate_challenge(
        Track.DATA_ENGINEER
    )
    assert challenge.blueprint_ids == ()


async def test_an_error_of_our_own_is_not_hidden_behind_a_blueprint() -> None:
    check = Check()
    with pytest.raises(RuntimeError):
        await fallback(BrokenGenerator(), check).generate_challenge(Track.DATA_ENGINEER)
    assert check.seen == []


async def test_the_assessment_id_reaches_the_ai() -> None:
    seen: list[str | None] = []

    class Recording(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            seen.append(assessment_id)
            return await super().generate_challenge(track)

    await fallback(Recording()).generate_challenge(Track.DATA_ENGINEER, assessment_id="a-1")
    assert seen == ["a-1"]


# --- Refused ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("check", "catalog"),
    [
        (Check(filled=ChallengeDefect("the expected solution fails a test")), CATALOG),
        (Check(filled=ExecutionBusy()), CATALOG),
        (Check(), EMPTY),
        (Check(), BlueprintCatalog(blueprints=CATALOG.blueprints, scenarios={})),
        (
            Check(),
            BlueprintCatalog(
                blueprints=(
                    Blueprint(
                        blueprint_id="bad",
                        track=Track.DATA_ENGINEER,
                        part=1,
                        fill=_without_points,
                    ),
                    CATALOG.blueprints[1],
                ),
                scenarios=CATALOG.scenarios,
            ),
        ),
    ],
    ids=["filled-fails-the-check", "no-free-slot", "no-blueprint", "no-scenario", "broken-blueprint"],
)
async def test_br002_with_no_ai_and_no_blueprint_that_holds_the_start_is_refused(
    check: Check, catalog: BlueprintCatalog
) -> None:
    with pytest.raises(AppError) as refused:
        await fallback(UnavailableGenerator(), check, catalog=catalog).generate_challenge(Track.DATA_ENGINEER)
    assert refused.value.code is ErrorCode.SERVICE_UNAVAILABLE


async def test_an_ai_challenge_that_could_not_be_checked_is_never_shown_nor_replaced() -> None:
    # No free slot says nothing about the challenge, and a filled one would need a slot too.
    check = Check(ai=ExecutionBusy())
    with pytest.raises(AppError) as refused:
        await fallback(FakeGenerator(), check).generate_challenge(Track.DATA_ENGINEER)
    assert refused.value.code is ErrorCode.SERVICE_UNAVAILABLE
    assert len(check.seen) == 1


async def test_br002_the_app_checks_the_ai_challenge_on_the_real_executor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.main.CATALOG", EMPTY)  # nothing can take the place of a refused one
    sql = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=100, max_concurrent=2)
    settings = make_settings()
    good = await with_blueprints(settings, FakeGenerator(), sql, None).generate_challenge(Track.DATA_ENGINEER)
    assert good.parts == (PART, PART)

    class Solved(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            challenge = await super().generate_challenge(track)
            return replace(challenge, parts=(PART, replace(PART, starter_code=PART.expected_solution)))

    with pytest.raises(AppError):
        await with_blueprints(settings, Solved(), sql, None).generate_challenge(Track.DATA_ENGINEER)


# --- Through the API --------------------------------------------------------------------------------------


async def test_br002_a_start_with_the_ai_down_gives_a_filled_challenge_without_its_answer_key(
    app: FastAPI, client: AsyncClient, outbox: Outbox
) -> None:
    app.state.challenge_generator = fallback(UnavailableGenerator())
    await login(client, outbox)

    response = await client.post(GENERATE, json=DATA)

    assert response.status_code == 201, response.text
    repository: SqlAssessmentRepository = app.state.assessments._assessments
    account = await app.state.auth.current_account(client.cookies["attest_access"])
    stored = await repository.get_owned(UUID(response.json()["id"]), account.id)
    assert stored is not None
    assert stored.challenge is not None
    # Kept on the server for audit (BR-002) and for grading (BR-018)...
    assert stored.challenge.blueprint_ids == ("orders-1", "orders-2")
    for part in stored.challenge.parts:
        assert len(part.answer_points) == 2
        # ...and never in the answer.
        points = [point for group in part.answer_points for point in group]
        for secret in (part.expected_solution, *part.prepared_questions, *points):
            assert secret not in response.text
    assert "blueprint" not in response.text
    assert "orders-1" not in response.text


async def test_br002_a_refused_start_leaves_no_assessment_and_does_not_lock_the_account(
    app: FastAPI, client: AsyncClient, outbox: Outbox
) -> None:
    app.state.challenge_generator = fallback(UnavailableGenerator(), catalog=EMPTY)
    await login(client, outbox)
    refused = await client.post(GENERATE, json=DATA)
    assert refused.status_code == 503
    assert error_code(refused) == "SERVICE_UNAVAILABLE"

    app.state.challenge_generator = fallback(FakeGenerator())
    assert (await client.post(GENERATE, json=DATA)).status_code == 201
