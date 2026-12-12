"""The web's `certificate.listMine` against this API over real HTTP (ADR 0004, BR-008, ADR 0005).

Opt-in, local only: `ATTEST_TEST_BFF=1`, `ATTEST_TEST_POSTGRES_URL` (a disposable database per run, its
schema from `alembic upgrade head`) and `ATTEST_TEST_REDIS_URL` (a disposable Redis: logging in writes
refresh tokens and counters there). Needs `node` and `apps/web/node_modules`.

The production app (`src.main:app`) runs under uvicorn. Two synthetic accounts log in; the owner gets three
assessments stored as passed by SQL (only a test writes a pass: D-03 is open) and their certificates issued
through `POST /api/v1/certificate/generate`, so each is sealed by the production code. One stored row is
then changed, so its hash no longer recomputes. `apps/web/tests/certificateListApi.integration.test.ts`
then calls the real tRPC procedure with `API_URL` pointed at the running API: the whole list in order,
paging by FastAPI's cursor, the tampered certificate invalid with no record fields, another account's
empty list and refused cursor, no session, and a second app with no database answering unavailable.
"""

import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import get_settings
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AccountRow
from tests.assessment_fakes import challenge
from tests.disposable_postgres import disposable_database
from tests.live_stack import API_DIR, NODE, WEB_DEPENDENCIES, as_json, run_node_test, running_api

WEB_TEST = "tests/certificateListApi.integration.test.ts"
NODE_TESTS = 9
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("ATTEST_TEST_REDIS_URL", "")
ORIGIN = "http://127.0.0.1:3999"
ACCOUNTS = {"owner": "list-owner@example.com", "other": "list-other@example.com"}
CERTIFICATES = 3

# An assessment as the row stores a pass after `0004_assessment_progress`. Only the grade writes one in
# production; here SQL stands in for it, within `ck_assessments_passed_graded`.
PASSED = (
    "status = 'passed', ended_at = now(), submitted_at = now(), submission = '{}',"
    " interview_ended_at = now(), technical_score = 87, reasoning_score = 74, independence_score = 91,"
    " final_score = 82, graded_at = now()"
)

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("ATTEST_TEST_BFF"), reason="ATTEST_TEST_BFF is not set"),
    pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set"),
    pytest.mark.skipif(not REDIS_URL, reason="ATTEST_TEST_REDIS_URL is not set"),
    pytest.mark.skipif(NODE is None, reason="node is not installed"),
    pytest.mark.skipif(not WEB_DEPENDENCIES, reason="apps/web dependencies are not installed"),
]


async def _migrate(database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("ENVIRONMENT", "dev")
    get_settings.cache_clear()
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    try:
        await anyio.to_thread.run_sync(command.upgrade, config, "head")
    finally:
        get_settings.cache_clear()


async def _seed_accounts(database_url: str, password: str) -> dict[str, uuid.UUID]:
    engine = create_engine(database_url)
    ids = {role: uuid.uuid4() for role in ACCOUNTS}
    try:
        hashed = await BcryptPasswordHasher(rounds=4).hash(password)
        now = datetime.now(UTC)
        async with async_sessionmaker(engine)() as session, session.begin():
            for role, email in ACCOUNTS.items():
                session.add(
                    AccountRow(
                        id=ids[role],
                        email=email,
                        name="Synthetic List Candidate",
                        password_hash=hashed,
                        email_verified_at=now,
                        created_at=now,
                    )
                )
    finally:
        await engine.dispose()
    return ids


async def _seed_passes(database_url: str, account_id: uuid.UUID) -> list[uuid.UUID]:
    """Assessments started through main's repository, then set to passed by SQL."""
    engine = create_engine(database_url)
    ids: list[uuid.UUID] = []
    try:
        repository = SqlAssessmentRepository(create_session_factory(engine))
        for _ in range(CERTIFICATES):
            assessment_id = uuid.uuid4()
            started = datetime.now(UTC)
            assert await repository.reserve(assessment_id, account_id, Track.DATA_ENGINEER, started)
            assert await repository.show_challenge(assessment_id, challenge(), started + timedelta(hours=1))
            async with engine.begin() as conn:
                await conn.execute(
                    text(f"UPDATE assessments SET {PASSED} WHERE id = :id"),  # noqa: S608 (a fixed fragment)
                    {"id": assessment_id},
                )
            ids.append(assessment_id)
    finally:
        await engine.dispose()
    return ids


async def _tamper_and_read(
    database_url: str, assessment_id: uuid.UUID
) -> tuple[str, list[dict[str, object]]]:
    """Changes one stored score, so that row no longer recomputes; returns its hash and every row's facts."""
    engine = create_engine(database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE certificates SET technical_score = 100 WHERE assessment_id = :id"),
                {"id": assessment_id},
            )
            tampered = await conn.scalar(
                text("SELECT certificate_hash FROM certificates WHERE assessment_id = :id"),
                {"id": assessment_id},
            )
            rows = (
                await conn.execute(
                    text("SELECT certificate_hash, assessment_id, track, issued_at FROM certificates")
                )
            ).all()
    finally:
        await engine.dispose()
    assert isinstance(tampered, str)
    facts = [
        {
            "hash": row.certificate_hash,
            "assessmentId": str(row.assessment_id),
            "track": row.track,
            "at": row.issued_at,
        }
        for row in rows
    ]
    return tampered, facts


def _expected(tampered: str, facts: list[dict[str, object]]) -> list[dict[str, object]]:
    """The agreed order (issue time, then hash, both descending) and shape (no record fields when invalid)."""
    ordered = sorted(facts, key=lambda fact: (fact["at"], fact["hash"]), reverse=True)
    items: list[dict[str, object]] = []
    for fact in ordered:
        if fact["hash"] == tampered:
            items.append(
                {
                    "integrity": "invalid",
                    "certificateHash": fact["hash"],
                    "assessmentId": fact["assessmentId"],
                }
            )
            continue
        issued_at = fact["at"]
        assert isinstance(issued_at, datetime)
        items.append(
            {
                "integrity": "valid",
                "certificateHash": fact["hash"],
                "assessmentId": fact["assessmentId"],
                "track": fact["track"],
                "issuedAt": issued_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )
    return items


def _cookie(client: httpx.AsyncClient) -> str:
    return "; ".join(f"{name}={value}" for name, value in client.cookies.items())


async def _login(api_url: str, email: str, password: str) -> httpx.AsyncClient:
    client = httpx.AsyncClient(base_url=api_url, headers={"origin": ORIGIN}, timeout=15)
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client


async def test_certificate_list_procedure_against_the_running_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = f"Synthetic-{secrets.token_urlsafe(18)}!"
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        await _migrate(database_url, monkeypatch)
        account_ids = await _seed_accounts(database_url, password)
        assessments = await _seed_passes(database_url, account_ids["owner"])
        api_env = {"REDIS_URL": REDIS_URL, "SECRET_KEY": secrets.token_hex(32), "FRONTEND_ORIGINS": ORIGIN}
        with (
            running_api(tmp_path, database_url, api_env) as (api_url, log),
            running_api(tmp_path, None, api_env) as (unwired_url, unwired_log),
        ):
            owner = await _login(api_url, ACCOUNTS["owner"], password)
            other = await _login(api_url, ACCOUNTS["other"], password)
            try:
                for assessment_id in assessments:
                    issued = await owner.post(
                        "/api/v1/certificate/generate", json={"assessmentId": str(assessment_id)}
                    )
                    assert issued.status_code == 201, issued.text
                tampered, facts = await _tamper_and_read(database_url, assessments[1])
                expected = _expected(tampered, facts)
                fixture = {
                    "origin": ORIGIN,
                    "ownerCookie": _cookie(owner),
                    "otherCookie": _cookie(other),
                    "expected": expected,
                    "tamperedHash": tampered,
                    "unwiredApiUrl": unwired_url,
                }
                output = run_node_test(
                    WEB_TEST,
                    {"API_URL": api_url, "ATTEST_CERTIFICATE_LIST_INTEGRATION": as_json(fixture)},
                    expected_passes=NODE_TESTS,
                )
                listed = await owner.get("/api/v1/account/certificates")
            finally:
                await owner.aclose()
                await other.aclose()
            api_log = log.read_text() + unwired_log.read_text()

    assert listed.headers["cache-control"] == "no-store"
    hashes = [str(item["certificateHash"]) for item in expected]
    for private in (password, *ACCOUNTS.values(), "attest_access=", "attest_refresh=", *hashes):
        assert private not in api_log, "a credential, e-mail or whole certificate id reached the API log"
    for private in (password, *ACCOUNTS.values()):
        assert private not in output, "a credential or e-mail reached the node output"
