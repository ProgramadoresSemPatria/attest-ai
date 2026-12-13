"""An assessment from start to end through the API (BR-001, BR-002, BR-014, BR-017).

The concurrent starts on real connections are in `test_migrations.py`, on PostgreSQL.
"""

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeServer
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    PythonPartContent,
    SourceFile,
    TypeScriptPartContent,
)
from src.application.use_cases.assessments import AssessmentUseCases
from src.domain.policies.assessment_limits import ASSESSMENTS_PER_IP_PER_HOUR, EXECUTIONS_PER_ASSESSMENT
from src.domain.policies.assessment_start import AVAILABLE_TRACKS, CODE_TRACKS, PastAssessment
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.models import AssessmentRow
from src.presentation.schemas.challenge import part_response
from tests.conftest import Outbox
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_challenge_generation import (
    GENERATE,
    PART,
    BrokenGenerator,
    FakeGenerator,
    UnavailableGenerator,
)
from tests.test_part_tests import PART as CODE_PART
from tests.test_part_tests import FakeSandbox

pytestmark = pytest.mark.anyio

ASSESSMENT = "/api/v1/assessment"
EXECUTE = "/api/v1/challenge/execute"
DATA = {"track": "data_engineer"}
UNKNOWN = "00000000-0000-4000-8000-000000000000"


class Clock:
    """The use case's clock; login keeps the real one."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 12, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def repository(app: FastAPI) -> SqlAssessmentRepository:
    stored: SqlAssessmentRepository = app.state.assessments._assessments
    return stored


@pytest.fixture(autouse=True)
async def _ready(
    app: FastAPI, client: AsyncClient, outbox: Outbox, clock: Clock, repository: SqlAssessmentRepository
) -> None:
    """A logged-in candidate, a working generator and a clock the test moves."""
    app.state.challenge_generator = FakeGenerator()
    app.state.assessments = AssessmentUseCases(
        repository,
        wait=timedelta(days=30),
        other_tracks_wait=timedelta(days=7),
        challenge_minutes=60,
        clock=clock,
    )
    await login(client, outbox, "candidate@example.com")


async def login(client: AsyncClient, outbox: Outbox, email: str) -> None:
    await create_verified_account(client, outbox, email)
    assert (await client.post(f"{AUTH}/login", json=creds(email))).status_code == 200


async def account_id(client: AsyncClient, app: FastAPI) -> UUID:
    account = await app.state.auth.current_account(client.cookies["attest_access"])
    found: UUID = account.id
    return found


async def start(client: AsyncClient) -> str:
    response = await client.post(GENERATE, json=DATA)
    assert response.status_code == 201, response.text
    started: str = response.json()["id"]
    return started


async def status_of(client: AsyncClient, assessment: str) -> str:
    response = await client.get(f"{ASSESSMENT}/{assessment}")
    assert response.status_code == 200, response.text
    status: str = response.json()["status"]
    return status


# --- Start and open ----------------------------------------------------------------------------------------


async def test_br002_the_stored_challenge_comes_back_without_the_answer_key(client: AsyncClient) -> None:
    started = await client.post(GENERATE, json=DATA)
    opened = await client.get(f"{ASSESSMENT}/{started.json()['id']}")

    assert opened.status_code == 200
    assert opened.json() == started.json()
    assert opened.json() == {
        "id": started.json()["id"],
        "track": "data_engineer",
        "status": "in_progress",
        "started_at": "2026-12-12T12:00:00Z",
        "deadline": "2026-12-12T13:00:00Z",
        "ended_at": None,
        "scenario": "Orders per day",
        "parts": [
            {
                "kind": "sql",
                "statement": "Count the orders per day",
                "starter_code": "SELECT 1",
                "tables": [
                    {
                        "name": "orders",
                        "columns": [{"name": "id", "sql_type": "INTEGER"}],
                        "rows": [["1"], ["2"]],
                    }
                ],
            }
        ]
        * 2,
        "not_passed_reasons": [],
        "submission": None,
        "turns": [],
        "questions_total": 0,
        "interview_finished": False,
        "report": None,
        "feedback": None,
    }


async def test_br002_the_server_keeps_the_whole_challenge(
    app: FastAPI, client: AsyncClient, repository: SqlAssessmentRepository
) -> None:
    started = UUID(await start(client))
    stored = await repository.get_owned(started, await account_id(client, app))
    assert stored is not None
    assert stored.challenge == GeneratedChallenge(
        track=Track.DATA_ENGINEER, seed=12345, scenario="Orders per day", parts=(PART, PART)
    )
    assert PART.expected_solution not in repr(stored)


async def test_br002_a_challenge_stored_before_blueprints_still_opens(
    app: FastAPI, client: AsyncClient, repository: SqlAssessmentRepository
) -> None:
    started = UUID(await start(client))
    async with repository._sessions() as session:
        row = await session.get(AssessmentRow, started)
        assert row is not None
        assert row.challenge is not None
        old = deepcopy(row.challenge)
        del old["blueprint_ids"]
        parts = old["parts"]
        assert isinstance(parts, list)
        for part in parts:
            del part["answer_points"]
        row.challenge = old
        await session.commit()

    stored = await repository.get_owned(started, await account_id(client, app))

    assert stored is not None
    assert stored.challenge is not None
    assert stored.challenge.blueprint_ids == ()
    assert [part.answer_points for part in stored.challenge.parts] == [(), ()]


@pytest.mark.parametrize(
    ("track", "kind"),
    [(Track.FULL_STACK_ENGINEER, TypeScriptPartContent), (Track.AI_ENGINEER, PythonPartContent)],
)
async def test_a_code_challenge_is_stored_and_read_back_unchanged(
    app: FastAPI,
    client: AsyncClient,
    repository: SqlAssessmentRepository,
    clock: Clock,
    track: Track,
    kind: type[TypeScriptPartContent | PythonPartContent],
) -> None:
    content = kind(files=(), visible_tests=(SourceFile("a", "a"),), hidden_tests=(SourceFile("b", "b"),))
    part = ChallengePart("s", "c", "e", ("q1", "q2"), content)
    challenge = GeneratedChallenge(track=track, seed=1, scenario="x\x00y", parts=(part,))
    owner, assessment = await account_id(client, app), uuid4()
    assert await repository.reserve(assessment, owner, track, clock.now)
    assert await repository.show_challenge(assessment, challenge, clock.now)

    stored = await repository.get_owned(assessment, owner)

    assert stored is not None
    assert stored.challenge == challenge


@pytest.mark.parametrize(
    ("kind", "name"), [(TypeScriptPartContent, "typescript"), (PythonPartContent, "python")]
)
async def test_br002_a_code_part_shows_its_files_and_visible_tests_only(
    kind: type[TypeScriptPartContent | PythonPartContent], name: str
) -> None:
    content = kind(
        files=(SourceFile("model", "fake"),),
        visible_tests=(SourceFile("visible", "shown"),),
        hidden_tests=(SourceFile("hidden", "secret"),),
    )

    shown = part_response(ChallengePart("statement", "starter", "answer", ("q1", "q2"), content))

    assert shown.model_dump() == {
        "kind": name,
        "statement": "statement",
        "starter_code": "starter",
        "files": [{"path": "model", "content": "fake"}],
        "visible_tests": [{"path": "visible", "content": "shown"}],
    }


async def test_the_ai_calls_count_toward_the_stored_assessment(app: FastAPI, client: AsyncClient) -> None:
    seen: list[str | None] = []

    class Recording(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            seen.append(assessment_id)
            return await super().generate_challenge(track)

    app.state.challenge_generator = Recording()
    started = await start(client)
    assert seen == [started]


@pytest.mark.parametrize("track", ["ai_engineer", "full_stack_engineer"])
async def test_br001_a_track_whose_code_cannot_run_is_refused_before_the_ai(
    app: FastAPI, client: AsyncClient, track: str
) -> None:
    response = await client.post(GENERATE, json={"track": track})
    assert response.status_code == 422
    assert error_code(response) == "CHALLENGE_TRACK_UNAVAILABLE"
    assert app.state.challenge_generator.tracks == []
    await start(client)


@pytest.mark.parametrize(
    ("method", "path"), [("GET", f"{ASSESSMENT}/{UNKNOWN}"), ("POST", f"{ASSESSMENT}/{UNKNOWN}/abandon")]
)
async def test_the_routes_need_login_and_a_database(
    app: FastAPI, client: AsyncClient, method: str, path: str
) -> None:
    app.state.assessments = None
    assert (await client.request(method, path)).status_code == 503
    client.cookies.clear()
    assert (await client.request(method, path)).status_code == 401


async def test_answers_are_never_cached(client: AsyncClient) -> None:
    started = await client.post(GENERATE, json=DATA)
    opened = await client.get(f"{ASSESSMENT}/{started.json()['id']}")
    missing = await client.get(f"{ASSESSMENT}/{UNKNOWN}")
    refused = await client.post(GENERATE, json=DATA)
    for response in (started, opened, missing, refused):
        assert "no-store" in response.headers["cache-control"]


# --- One in progress (BR-014) ------------------------------------------------------------------------------


async def test_br014_a_second_start_is_refused_and_names_the_one_in_progress(
    app: FastAPI, client: AsyncClient
) -> None:
    current = await start(client)
    response = await client.post(GENERATE, json=DATA)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ASSESSMENT_IN_PROGRESS"
    assert response.json()["error"]["assessment_id"] == current
    assert len(app.state.challenge_generator.tracks) == 1


async def test_br014_a_start_while_the_first_still_generates_is_refused(
    app: FastAPI, client: AsyncClient
) -> None:
    second: list[Response] = []

    class Slow(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            second.append(await client.post(GENERATE, json=DATA))
            return await super().generate_challenge(track)

    app.state.challenge_generator = Slow()
    current = await start(client)
    assert [response.json()["error"]["assessment_id"] for response in second] == [current]


async def test_br014_a_start_that_loses_the_race_is_refused_by_the_database(
    app: FastAPI, client: AsyncClient, repository: SqlAssessmentRepository
) -> None:
    current = await start(client)

    class Late(SqlAssessmentRepository):
        """Its first look at the history happens before the other start is stored."""

        looked = False

        async def history(self, account_id: UUID) -> list[PastAssessment]:
            if not self.looked:
                self.looked = True
                return []
            return await super().history(account_id)

    app.state.assessments._assessments = Late(repository._sessions)
    response = await client.post(GENERATE, json=DATA)
    assert response.status_code == 409
    assert response.json()["error"]["assessment_id"] == current
    assert len(app.state.challenge_generator.tracks) == 1


async def test_br010_a_start_refused_by_br014_spends_nothing_of_the_ip_limit(
    app: FastAPI, client: AsyncClient, clock: Clock
) -> None:
    current = await start(client)
    for _ in range(ASSESSMENTS_PER_IP_PER_HOUR):
        assert (await client.post(GENERATE, json=DATA)).status_code == 409
    assert (await client.post(f"{ASSESSMENT}/{current}/abandon")).status_code == 200
    clock.now += timedelta(days=30)
    await start(client)


# --- Failed or lost generation -----------------------------------------------------------------------------


@pytest.mark.parametrize(("broken", "status"), [(UnavailableGenerator, 503), (BrokenGenerator, 500)])
async def test_br014_a_failed_generation_leaves_no_assessment_and_no_wait(
    app: FastAPI,
    client: AsyncClient,
    repository: SqlAssessmentRepository,
    broken: Callable[[], object],
    status: int,
) -> None:
    app.state.challenge_generator = broken()
    assert (await client.post(GENERATE, json=DATA)).status_code == status
    assert await repository.history(await account_id(client, app)) == []

    app.state.challenge_generator = FakeGenerator()
    await start(client)


async def test_br014_a_cancelled_start_gives_the_reservation_back(
    app: FastAPI, client: AsyncClient, repository: SqlAssessmentRepository
) -> None:
    generating = asyncio.Event()

    class Endless(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            generating.set()
            await asyncio.Event().wait()
            raise AssertionError("never reached")

    async def admit() -> None: ...

    owner = await account_id(client, app)
    use_cases: AssessmentUseCases = app.state.assessments
    starting = asyncio.create_task(
        use_cases.start(owner, Track.DATA_ENGINEER, generator=Endless(), admit=admit)
    )
    await generating.wait()
    assert [past.status for past in await repository.history(owner)] == [AssessmentStatus.GENERATING]
    starting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await starting
    assert await repository.history(owner) == []


async def test_br014_a_generation_lost_with_its_process_blocks_for_5_minutes_only(
    app: FastAPI, client: AsyncClient, repository: SqlAssessmentRepository, clock: Clock
) -> None:
    lost = uuid4()
    owner = await account_id(client, app)
    assert await repository.reserve(lost, owner, Track.DATA_ENGINEER, clock.now)
    opened = await client.get(f"{ASSESSMENT}/{lost}")
    assert (opened.json()["status"], opened.json()["scenario"], opened.json()["parts"]) == (
        "generating",
        None,
        [],
    )
    clock.now += timedelta(minutes=5)
    assert error_code(await client.post(GENERATE, json=DATA)) == "ASSESSMENT_IN_PROGRESS"
    clock.now += timedelta(seconds=1)
    assert await start(client) != str(lost)


async def test_an_assessment_abandoned_while_generating_stays_abandoned(
    app: FastAPI, client: AsyncClient
) -> None:
    started: list[str] = []

    class Abandoning(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            started.append(str(assessment_id))
            assert (await client.post(f"{ASSESSMENT}/{assessment_id}/abandon")).status_code == 200
            return await super().generate_challenge(track)

    app.state.challenge_generator = Abandoning()
    response = await client.post(GENERATE, json=DATA)
    assert response.status_code == 409
    assert error_code(response) == "ASSESSMENT_FINISHED"
    assert await status_of(client, started[0]) == "abandoned"


# --- Abandon and wait (BR-014) -----------------------------------------------------------------------------


async def test_br014_abandoning_starts_the_30_day_wait(client: AsyncClient, clock: Clock) -> None:
    current = await start(client)
    clock.now += timedelta(minutes=10)
    abandoned = await client.post(f"{ASSESSMENT}/{current}/abandon")
    assert abandoned.status_code == 200
    assert abandoned.json()["status"] == "abandoned"
    assert abandoned.json()["ended_at"] == "2026-12-12T12:10:00Z"

    clock.now += timedelta(days=29)
    early = await client.post(GENERATE, json=DATA)
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "ASSESSMENT_WAITING_PERIOD"
    assert early.json()["error"]["opens_at"] == "2027-01-11T12:10:00+00:00"

    clock.now += timedelta(days=1)
    await start(client)


async def test_br014_abandoning_again_keeps_the_first_end(client: AsyncClient, clock: Clock) -> None:
    current = await start(client)
    first = await client.post(f"{ASSESSMENT}/{current}/abandon")
    clock.now += timedelta(days=3)
    again = await client.post(f"{ASSESSMENT}/{current}/abandon")
    assert again.status_code == 200
    assert again.json() == first.json()


async def test_br014_another_accounts_assessment_answers_not_found(
    app: FastAPI, client: AsyncClient, outbox: Outbox
) -> None:
    owned = await start(client)
    transport = ASGITransport(app=app, client=("203.0.113.8", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as other:
        await login(other, outbox, "other@example.com")

        async def answer(call: Awaitable[Response]) -> tuple[int, str]:
            response = await call
            return response.status_code, response.text

        opened = await answer(other.get(f"{ASSESSMENT}/{owned}"))
        abandoned = await answer(other.post(f"{ASSESSMENT}/{owned}/abandon"))
        assert opened[0] == 404
        assert opened == await answer(other.get(f"{ASSESSMENT}/{UNKNOWN}"))
        assert abandoned == await answer(other.post(f"{ASSESSMENT}/{UNKNOWN}/abandon")) == opened
        await start(other)  # one in progress per account, not for everyone
    assert await status_of(client, owned) == "in_progress"


# --- Challenge time (BR-017) -------------------------------------------------------------------------------


async def test_br017_generation_does_not_spend_the_candidates_time(
    app: FastAPI, client: AsyncClient, clock: Clock
) -> None:
    class Slow(FakeGenerator):
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            clock.now += timedelta(seconds=90)
            return await super().generate_challenge(track)

    app.state.challenge_generator = Slow()
    response = await client.post(GENERATE, json=DATA)
    assert response.json()["deadline"] == "2026-12-12T13:01:30Z"


async def test_br017_the_time_ends_on_the_server_30_seconds_after_the_deadline(
    client: AsyncClient, clock: Clock
) -> None:
    current = await start(client)
    clock.now += timedelta(minutes=60, seconds=30)
    assert await status_of(client, current) == "in_progress"

    clock.now += timedelta(seconds=1)
    ended = (await client.get(f"{ASSESSMENT}/{current}")).json()
    assert ended["status"] == "not_passed"
    assert ended["not_passed_reasons"] == ["time_over"]
    assert ended["ended_at"] == ended["deadline"] == "2026-12-12T13:00:00Z"

    late = await client.post(f"{ASSESSMENT}/{current}/abandon")
    assert late.status_code == 409
    assert error_code(late) == "ASSESSMENT_FINISHED"


async def test_br017_the_wait_counts_from_the_end_of_the_time_not_from_the_next_visit(
    client: AsyncClient, clock: Clock
) -> None:
    await start(client)
    clock.now += timedelta(days=29)  # nobody opened it since: this start is what closes it
    early = await client.post(GENERATE, json=DATA)
    assert early.json()["error"]["opens_at"] == "2027-01-11T13:00:00+00:00"
    clock.now += timedelta(days=1, hours=1)
    await start(client)


async def test_a_redis_outage_refuses_the_start_and_stores_nothing(
    app: FastAPI, client: AsyncClient, redis_server: FakeServer, repository: SqlAssessmentRepository
) -> None:
    owner = await account_id(client, app)
    redis_server.connected = False
    assert (await client.post(GENERATE, json=DATA)).status_code == 503
    assert await repository.history(owner) == []


# --- Execute before submitting (BR-019) --------------------------------------------------------------------


async def test_br019_execute_runs_sql_on_visible_data_only(client: AsyncClient) -> None:
    current = await start(client)
    right = await client.post(
        EXECUTE, json={"assessment_id": current, "part": 1, "code": PART.expected_solution}
    )
    assert right.status_code == 200
    assert right.json() == {"visible_pass": True, "error": None, "rows": [[2]], "truncated": False}

    wrong = await client.post(EXECUTE, json={"assessment_id": current, "part": 1, "code": "SELECT 99"})
    assert wrong.status_code == 200
    assert wrong.json() == {"visible_pass": False, "error": None, "rows": [[99]], "truncated": False}


async def test_br019_execute_runs_code_part_visible_tests_in_the_sandbox(
    app: FastAPI, client: AsyncClient, clock: Clock, repository: SqlAssessmentRepository
) -> None:
    class CodeGenerator:
        async def generate_challenge(
            self, track: Track, assessment_id: str | None = None
        ) -> GeneratedChallenge:
            return GeneratedChallenge(track=track, seed=7, scenario="AI", parts=(CODE_PART, CODE_PART))

    sandbox = FakeSandbox({"bad": {"test_shown.py"}})
    app.state.challenge_generator = CodeGenerator()
    app.state.code_executor = sandbox
    app.state.assessments = AssessmentUseCases(
        repository,
        wait=timedelta(days=30),
        other_tracks_wait=timedelta(days=7),
        challenge_minutes=60,
        open_tracks=AVAILABLE_TRACKS | CODE_TRACKS,
        clock=clock,
    )
    started = await client.post(GENERATE, json={"track": "ai_engineer"})
    assert started.status_code == 201
    current = started.json()["id"]

    passed = await client.post(EXECUTE, json={"assessment_id": current, "part": 1, "code": "good"})
    assert passed.status_code == 200
    assert passed.json() == {"visible_pass": True, "error": None, "rows": None, "truncated": False}
    assert sandbox.runs == [("good", ["test_shown.py"])]

    failed = await client.post(EXECUTE, json={"assessment_id": current, "part": 2, "code": "bad"})
    assert failed.status_code == 200
    assert failed.json() == {
        "visible_pass": False,
        "error": "assert 1 == 2",
        "rows": None,
        "truncated": False,
    }

    app.state.code_executor = None
    busy = await client.post(EXECUTE, json={"assessment_id": current, "part": 1, "code": "good"})
    assert busy.status_code == 503
    assert error_code(busy) == "SERVICE_UNAVAILABLE"


async def test_br019_execute_checks_owner_time_part_and_per_assessment_limit(
    app: FastAPI, client: AsyncClient, outbox: Outbox, clock: Clock
) -> None:
    current = await start(client)
    assert (
        await client.post(EXECUTE, json={"assessment_id": UNKNOWN, "part": 1, "code": "SELECT 1"})
    ).status_code == 404

    transport = ASGITransport(app=app, client=("203.0.113.9", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as other:
        await login(other, outbox, "intruder@example.com")
        stolen = await other.post(EXECUTE, json={"assessment_id": current, "part": 1, "code": "SELECT 1"})
        assert stolen.status_code == 404

    bad_part = await client.post(EXECUTE, json={"assessment_id": current, "part": 3, "code": "SELECT 1"})
    assert bad_part.status_code == 422

    for _ in range(EXECUTIONS_PER_ASSESSMENT):
        ok = await client.post(
            EXECUTE, json={"assessment_id": current, "part": 1, "code": PART.expected_solution}
        )
        assert ok.status_code == 200

    over = await client.post(
        EXECUTE, json={"assessment_id": current, "part": 1, "code": PART.expected_solution}
    )
    assert over.status_code == 429
    assert error_code(over) == "TOO_MANY_ATTEMPTS"

    clock.now += timedelta(minutes=61)
    expired = await client.post(EXECUTE, json={"assessment_id": current, "part": 1, "code": "SELECT 1"})
    assert expired.status_code == 409
    assert error_code(expired) == "ASSESSMENT_FINISHED"
