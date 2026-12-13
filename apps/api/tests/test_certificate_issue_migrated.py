"""Certificate issue end to end on a database built only by the Alembic migrations (BR-008, BR-009, ADR 0004).

Opt-in, like `tests/test_migrations.py`: needs `ATTEST_TEST_POSTGRES_URL`. Each test makes its own disposable
database, upgrades it with the Alembic CLI (no table comes from the models) and drops it. The app is wired by
the production composition root from `DATABASE_URL` alone: the issue use case, its assessment reader, the name
store and verification are the ones `create_app` builds. Only auth is injected (fakeredis instead of Redis).

Each assessment is started through main's repository, then set to one of the eight statuses by SQL within
the `0004_assessment_progress` CHECKs, standing in for the grade completion (BR-007), which the lifecycle
suites run. Every status but `passed` is refused; a passed one without a name is refused too and stays
passed, issued later on request.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from src.domain.value_objects.track import Track
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.main import create_app
from tests.assessment_fakes import challenge
from tests.conftest import Outbox, make_auth, make_settings
from tests.disposable_postgres import disposable_database
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_migrations import POSTGRES_URL, alembic, needs_postgres, ok

pytestmark = [pytest.mark.anyio, needs_postgres]

GENERATE = "/api/v1/certificate/generate"
VERIFY = "/api/v1/certificate/{}"
NAME = "/api/v1/account/name"
LIST = "/api/v1/account/certificates"
SUMMARY_KEYS = {"candidateName", "track", "issuedAt", "technicalScore", "reasoningScore", "independenceScore"}

# Each state as the assessment row stores it, after `0004_assessment_progress`. Only the grade completion
# writes `passed` and a graded `not_passed` in production; here SQL stands in for it, within the CHECKs.
_SUBMITTED = "submitted_at = now(), submission = '{}'"
_INTERVIEWED = f"{_SUBMITTED}, interview_ended_at = now()"
_GRADED = (
    f"{_INTERVIEWED}, technical_score = 87, reasoning_score = 74, independence_score = 91,"
    " final_score = 82, graded_at = now()"
)
STATES: dict[str, str | None] = {
    "generating": None,  # reserved, no challenge yet
    "in_progress": "status = 'in_progress'",
    "submitted": f"status = 'submitted', {_SUBMITTED}",
    "interviewing": f"status = 'interviewing', {_SUBMITTED}",
    # The AI could not grade (BR-018): interview over, no grade, never a pass.
    "pending": f"status = 'pending', {_INTERVIEWED}",
    "not_passed": f"status = 'not_passed', ended_at = now(), {_GRADED}",
    # Time over or no part answered: ended with no grade.
    "not_passed_ungraded": "status = 'not_passed', ended_at = now()",
    "abandoned": "status = 'abandoned', ended_at = now()",
    "passed": f"status = 'passed', ended_at = now(), {_GRADED}",
}


@dataclass
class Migrated:
    app: FastAPI
    engine: AsyncEngine
    owner: AsyncClient
    stranger: AsyncClient
    owner_id: uuid.UUID
    stranger_id: uuid.UUID

    async def seed(self, account_id: uuid.UUID, state: str) -> uuid.UUID:
        """One assessment started through main's repository, then set to `state` by SQL."""
        assessment_id = uuid.uuid4()
        repository = SqlAssessmentRepository(create_session_factory(self.engine))
        started = datetime.now(UTC)
        assert await repository.reserve(assessment_id, account_id, Track.DATA_ENGINEER, started)
        fragment = STATES[state]
        if fragment is None:
            return assessment_id
        assert await repository.show_challenge(assessment_id, challenge(), started + timedelta(hours=1))
        async with self.engine.begin() as conn:
            await conn.execute(
                text(f"UPDATE assessments SET {fragment} WHERE id = :id"),  # noqa: S608 (fixed fragments above)
                {"id": assessment_id},
            )
        return assessment_id

    async def certificates(self, assessment_id: uuid.UUID) -> int:
        async with self.engine.connect() as conn:
            count = await conn.scalar(
                text("SELECT count(*) FROM certificates WHERE assessment_id = :id"), {"id": assessment_id}
            )
        assert isinstance(count, int)
        return count


async def _login(client: AsyncClient, outbox: Outbox, email: str) -> uuid.UUID:
    await create_verified_account(client, outbox, email)
    assert (await client.post(f"{AUTH}/login", json=creds(email))).status_code == 200
    return uuid.UUID((await client.get(f"{AUTH}/session")).json()["id"])


async def _generate(client: AsyncClient, assessment_id: uuid.UUID) -> Response:
    return await client.post(GENERATE, json={"assessmentId": str(assessment_id)})


@pytest.fixture
async def migrated(tmp_path: Path) -> AsyncIterator[Migrated]:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
        attempts = RedisAttemptCounter(redis)
        outbox = Outbox()
        auth = make_auth(
            SqlAccountRepository(create_session_factory(engine)), redis, outbox, attempts=attempts
        )
        app = create_app(make_settings(database_url=database_url), auth=auth, attempts=attempts)
        assert app.state.certificate_issue is not None, "the composition root wires issue from DATABASE_URL"
        try:
            async with app.router.lifespan_context(app):  # disposes the app's own engine on the way out
                owner_transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
                stranger_transport = ASGITransport(app=app, client=("203.0.113.8", 50000))
                async with (
                    AsyncClient(transport=owner_transport, base_url="http://testserver") as owner,
                    AsyncClient(transport=stranger_transport, base_url="http://testserver") as stranger,
                ):
                    owner_id = await _login(owner, outbox, "owner@example.com")
                    stranger_id = await _login(stranger, outbox, "stranger@example.com")
                    yield Migrated(app, engine, owner, stranger, owner_id, stranger_id)
        finally:
            await redis.aclose()
            await engine.dispose()


async def test_ownership_unknown_and_another_accounts_assessment_answer_the_same_404(
    migrated: Migrated,
) -> None:
    owners = await migrated.seed(migrated.owner_id, "passed")
    assert (await migrated.owner.put(NAME, json={"name": "Maria Silva"})).status_code == 200

    theirs = await _generate(migrated.stranger, owners)
    unknown = await _generate(migrated.stranger, uuid.uuid4())

    assert theirs.status_code == unknown.status_code == 404
    assert theirs.json() == unknown.json() == {"error": {"code": "NOT_FOUND", "message": "Not found."}}
    assert await migrated.certificates(owners) == 0


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("generating", "not_finished"),
        ("in_progress", "not_finished"),
        ("submitted", "not_finished"),
        ("interviewing", "not_finished"),
        ("pending", "not_finished"),
        ("not_passed", "not_passed"),
        ("not_passed_ungraded", "not_passed"),
        ("abandoned", "not_passed"),
    ],
)
async def test_an_assessment_not_eligible_is_refused_with_its_reason(
    migrated: Migrated, state: str, reason: str
) -> None:
    assert (await migrated.owner.put(NAME, json={"name": "Maria Silva"})).status_code == 200
    assessment_id = await migrated.seed(migrated.owner_id, state)

    response = await _generate(migrated.owner, assessment_id)

    assert response.status_code == 409
    assert error_code(response) == "CERTIFICATE_NOT_ELIGIBLE"
    assert response.json()["error"]["reason"] == reason
    assert await migrated.certificates(assessment_id) == 0


async def test_an_eligible_assessment_without_a_name_asks_for_one(migrated: Migrated) -> None:
    assessment_id = await migrated.seed(migrated.owner_id, "passed")

    response = await _generate(migrated.owner, assessment_id)

    assert response.status_code == 409
    assert error_code(response) == "CANDIDATE_NAME_REQUIRED"
    assert await migrated.certificates(assessment_id) == 0

    # Passed without a certificate is a lasting state: the assessment stays passed, and issue works once the
    # candidate saves a name.
    async with migrated.engine.connect() as conn:
        status = await conn.scalar(
            text("SELECT status FROM assessments WHERE id = :id"), {"id": assessment_id}
        )
    assert status == "passed"
    assert (await migrated.owner.get(LIST)).json() == {"items": [], "nextCursor": None}
    assert (await migrated.owner.put(NAME, json={"name": "Maria Silva"})).status_code == 200
    assert (await _generate(migrated.owner, assessment_id)).status_code == 201
    assert await migrated.certificates(assessment_id) == 1


async def test_concurrent_requests_issue_one_certificate_with_a_name_snapshot_publicly_verifiable(
    migrated: Migrated,
) -> None:
    assessment_id = await migrated.seed(migrated.owner_id, "passed")
    assert (await migrated.owner.put(NAME, json={"name": "Maria Silva"})).status_code == 200

    responses = await asyncio.gather(*(_generate(migrated.owner, assessment_id) for _ in range(5)))

    assert sorted(r.status_code for r in responses) == [200, 200, 200, 200, 201]
    bodies = {r.content for r in responses}
    assert len(bodies) == 1, "every request answers the same certificate"
    issued = responses[0].json()
    assert set(issued["certificate"]) == SUMMARY_KEYS
    assert issued["certificate"] | {"issuedAt": None} == {
        "candidateName": "Maria Silva",
        "track": "data_engineer",
        "issuedAt": None,
        "technicalScore": 87,
        "reasoningScore": 74,
        "independenceScore": 91,
    }
    assert await migrated.certificates(assessment_id) == 1

    # The public page shows the issued certificate, with no login.
    async with AsyncClient(
        transport=ASGITransport(app=migrated.app), base_url="http://testserver"
    ) as anonymous:
        public = await anonymous.get(VERIFY.format(issued["certificateHash"]))
    assert public.status_code == 200
    assert public.json() == {"status": "valid", "certificate": issued["certificate"]}

    # A later name never reaches an issued certificate: issue and verification answer the stored one.
    assert (await migrated.owner.put(NAME, json={"name": "Maria S. Oliveira"})).status_code == 200
    again = await _generate(migrated.owner, assessment_id)
    assert again.status_code == 200
    assert again.json() == issued
    after = await migrated.owner.get(VERIFY.format(issued["certificateHash"]))
    assert after.json() == {"status": "valid", "certificate": issued["certificate"]}
    async with migrated.engine.connect() as conn:
        stored = await conn.scalar(
            text("SELECT candidate_name FROM certificates WHERE assessment_id = :id"), {"id": assessment_id}
        )
    assert stored == "Maria Silva"
    assert await migrated.certificates(assessment_id) == 1


async def test_the_owner_lists_the_issued_certificate_as_valid_and_no_one_else_sees_it(
    migrated: Migrated,
) -> None:
    """`GET /account/certificates` on the migrated schema, through the production wiring."""
    assert (await migrated.owner.get(LIST)).json() == {"items": [], "nextCursor": None}
    assessment_id = await migrated.seed(migrated.owner_id, "passed")
    assert (await migrated.owner.put(NAME, json={"name": "Maria Silva"})).status_code == 200
    issued = (await _generate(migrated.owner, assessment_id)).json()

    listed = await migrated.owner.get(LIST)

    assert listed.status_code == 200
    assert listed.headers["Cache-Control"] == "no-store"
    assert listed.json() == {
        "items": [
            {
                "integrity": "valid",
                "certificateHash": issued["certificateHash"],
                "assessmentId": str(assessment_id),
                "track": "data_engineer",
                "issuedAt": issued["certificate"]["issuedAt"],
            }
        ],
        "nextCursor": None,
    }
    assert (await migrated.stranger.get(LIST)).json() == {"items": [], "nextCursor": None}
    refused = await migrated.stranger.get(LIST, params={"cursor": issued["certificateHash"]})
    assert refused.status_code == 422

    # A row changed after sealing stays listed, as invalid, with nothing from its record.
    async with migrated.engine.begin() as conn:
        await conn.execute(
            text("UPDATE certificates SET technical_score = 100 WHERE assessment_id = :id"),
            {"id": assessment_id},
        )
    assert (await migrated.owner.get(LIST)).json()["items"] == [
        {
            "integrity": "invalid",
            "certificateHash": issued["certificateHash"],
            "assessmentId": str(assessment_id),
        }
    ]
