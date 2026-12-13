"""The logged-in candidate's own certificates (BR-008, ADR 0004): `GET /api/v1/account/certificates`.

Runs on SQLite in memory with foreign keys enforced, and again on PostgreSQL when `ATTEST_TEST_POSTGRES_URL`
names a local server (each test in a database of its own). The schema is the whole model, with the
certificates-to-assessments foreign key kept: ownership goes through stored assessments, never fakes. Each
assessment is started through main's repository, then stored as passed by SQL, as the grade completion stores
it (which also frees the account's one in-progress slot, BR-014); the list never reads an assessment's
status. Certificates are sealed by the production hasher and stored through the production repository.
"""

import dataclasses
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, event, text, update
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.ports.account_certificates import OwnedCertificatePage, UnknownCursor
from src.application.ports.certificate_repository import CertificateStored
from src.application.use_cases.account_certificates import (
    MAX_PAGE_SIZE,
    CertificateList,
    CursorRefused,
    ListAccountCertificates,
    ListedInvalid,
    ListedValid,
)
from src.domain.entities.account import Account
from src.domain.entities.certificate import StoredCertificate
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AssessmentRow, Base, CertificateRow
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.main import create_app
from tests.assessment_fakes import challenge
from tests.conftest import Outbox, make_auth, make_settings
from tests.disposable_postgres import disposable_database
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_certificate_hash import V1_RECORD

pytestmark = pytest.mark.anyio

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
POSTGRES = pytest.param(
    "postgres", marks=pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")
)
HASHER = Sha256CertificateHasher()
LIST = "/api/v1/account/certificates"
T0 = datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
VALID_KEYS = {"integrity", "certificateHash", "assessmentId", "track", "issuedAt"}
INVALID_KEYS = {"integrity", "certificateHash", "assessmentId"}


@asynccontextmanager
async def _engine(dialect: str) -> AsyncIterator[AsyncEngine]:
    if dialect == "sqlite":
        created = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)

        @event.listens_for(created.sync_engine, "connect")
        def _foreign_keys(connection: DBAPIConnection, _: object) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.close()

        try:
            async with created.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            yield created
        finally:
            await created.dispose()
        return
    async with disposable_database(POSTGRES_URL) as url:
        created = create_engine(url.render_as_string(hide_password=False))
        try:
            async with created.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            yield created
        finally:
            await created.dispose()


@pytest.fixture(params=["sqlite", POSTGRES])
async def engine(request: pytest.FixtureRequest) -> AsyncIterator[AsyncEngine]:
    async with _engine(request.param) as created:
        yield created


@pytest.fixture
def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(engine)


@pytest.fixture
def listing(sessions: async_sessionmaker[AsyncSession]) -> ListAccountCertificates:
    return ListAccountCertificates(SqlCertificateRepository(sessions, HASHER), HASHER)


async def _account(sessions: async_sessionmaker[AsyncSession]) -> UUID:
    account_id = uuid4()
    assert await SqlAccountRepository(sessions).add(
        Account(
            id=account_id,
            email=f"{account_id.hex}@example.com",
            password_hash="x" * 60,
            email_verified_at=T0,
            created_at=T0,
        )
    )
    return account_id


async def _issue(
    engine: AsyncEngine, account_id: UUID, issued_at: datetime = T0, track: Track = Track.DATA_ENGINEER
) -> StoredCertificate:
    """A stored assessment of the account and a sealed certificate for it, as issue stores one."""
    sessions = create_session_factory(engine)
    assessment_id = uuid4()
    repository = SqlAssessmentRepository(sessions)
    assert await repository.reserve(assessment_id, account_id, track, T0)
    assert await repository.show_challenge(assessment_id, challenge(), T0 + timedelta(hours=1))
    async with engine.begin() as conn:
        # What the grade completion stores for a pass (BR-007), within the `0004_assessment_progress` CHECKs.
        await conn.execute(
            update(AssessmentRow)
            .where(AssessmentRow.id == assessment_id)
            .values(
                status="passed",
                ended_at=T0,
                submission={},
                submitted_at=T0,
                interview_ended_at=T0,
                technical_score=V1_RECORD.technical_score,
                reasoning_score=V1_RECORD.reasoning_score,
                independence_score=V1_RECORD.independence_score,
                final_score=82,
                graded_at=T0,
            )
        )
    record = dataclasses.replace(V1_RECORD, assessment_id=assessment_id, issued_at=issued_at, track=track)
    sealed = HASHER.seal(record)
    certificate = StoredCertificate(record=record, certificate_hash=sealed.certificate_hash, salt=sealed.salt)
    stored = await SqlCertificateRepository(sessions, HASHER).add_once(certificate)
    assert isinstance(stored, CertificateStored)
    return certificate


def _valid(certificate: StoredCertificate) -> ListedValid:
    record = certificate.record
    return ListedValid(certificate.certificate_hash, record.assessment_id, record.track, record.issued_at)


def _invalid(certificate: StoredCertificate) -> ListedInvalid:
    return ListedInvalid(certificate.certificate_hash, certificate.record.assessment_id)


async def _page(
    listing: ListAccountCertificates, account_id: UUID, cursor: str | None = None, limit: int = 20
) -> CertificateList:
    page = await listing.list_page(account_id, cursor, limit)
    assert isinstance(page, CertificateList)
    return page


# --- The use case on the real store -------------------------------------------------------------------------


async def test_an_account_without_certificates_gets_an_empty_list(
    sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    assert await _page(listing, await _account(sessions)) == CertificateList((), None)


async def test_newest_first_ties_by_hash_and_pages_cover_each_certificate_once(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    owner = await _account(sessions)
    times = [
        T0,
        T0 + timedelta(days=1),
        T0 + timedelta(days=1),
        T0 + timedelta(days=2),
        T0 - timedelta(days=3),
    ]
    issued = [await _issue(engine, owner, at) for at in times]
    expected = sorted(issued, key=lambda c: (c.record.issued_at, c.certificate_hash), reverse=True)

    seen: list[ListedValid | ListedInvalid] = []
    cursor: str | None = None
    for _ in range(len(issued)):
        page = await _page(listing, owner, cursor, limit=2)
        seen.extend(page.certificates)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert cursor is None
    assert seen == [_valid(c) for c in expected]
    assert await _page(listing, owner, limit=MAX_PAGE_SIZE) == CertificateList(tuple(seen), None)


async def test_an_exactly_full_last_page_has_no_next_cursor(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    owner = await _account(sessions)
    for day in range(2):
        await _issue(engine, owner, T0 + timedelta(days=day))
    first = await _page(listing, owner, limit=1)
    assert first.next_cursor is not None
    second = await _page(listing, owner, first.next_cursor, limit=1)
    assert len(second.certificates) == 1
    assert second.next_cursor is None


async def test_only_the_accounts_own_certificates_are_listed(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    ana, bruno = await _account(sessions), await _account(sessions)
    anas = await _issue(engine, ana)
    brunos = await _issue(engine, bruno, T0 + timedelta(hours=1))

    assert await _page(listing, ana) == CertificateList((_valid(anas),), None)
    assert await _page(listing, bruno) == CertificateList((_valid(brunos),), None)
    assert await _page(listing, await _account(sessions)) == CertificateList((), None)


@pytest.mark.parametrize("cursor", ["", "A" * 64, "g" * 64, "0" * 63, "0" * 65, " " + "0" * 63])
async def test_a_malformed_cursor_is_refused_without_a_query(
    sessions: async_sessionmaker[AsyncSession], cursor: str
) -> None:
    class Unreachable:
        async def owned_page(
            self, account_id: UUID, after: str | None, limit: int
        ) -> OwnedCertificatePage | UnknownCursor:
            raise AssertionError("queried for a malformed cursor")

    assert await ListAccountCertificates(Unreachable(), HASHER).list_page(uuid4(), cursor) == CursorRefused()


async def test_another_accounts_or_an_unknown_hash_as_cursor_is_refused_alike(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    ana, bruno = await _account(sessions), await _account(sessions)
    await _issue(engine, ana)
    brunos = await _issue(engine, bruno)

    assert await listing.list_page(ana, brunos.certificate_hash) == CursorRefused()
    assert await listing.list_page(ana, "0" * 64) == CursorRefused()


async def test_a_tampered_certificate_stays_listed_as_invalid_with_no_record_field(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    owner = await _account(sessions)
    older = await _issue(engine, owner, T0)
    tampered = await _issue(engine, owner, T0 + timedelta(days=1))
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE certificates SET technical_score = 100 WHERE certificate_hash = :h"),
            {"h": tampered.certificate_hash},
        )

    page = await _page(listing, owner)

    assert page == CertificateList((_invalid(tampered), _valid(older)), None)


async def test_a_record_naming_another_assessment_is_invalid(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    """A row moved under another of the account's assessments: its own record still recomputes, but the
    assessment it is listed under is not the one it certifies. Not valid."""
    owner = await _account(sessions)
    moved = await _issue(engine, owner, T0)
    target = await _issue(engine, owner, T0 + timedelta(days=1))
    async with engine.begin() as conn:
        await conn.execute(
            delete(CertificateRow).where(CertificateRow.certificate_hash == target.certificate_hash)
        )
        await conn.execute(
            update(CertificateRow)
            .where(CertificateRow.certificate_hash == moved.certificate_hash)
            .values(assessment_id=target.record.assessment_id)
        )

    page = await _page(listing, owner)

    assert page == CertificateList(
        (ListedInvalid(moved.certificate_hash, target.record.assessment_id),), None
    )


async def test_an_undecodable_row_is_invalid_and_hides_no_other(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession], listing: ListAccountCertificates
) -> None:
    if engine.dialect.name != "sqlite":
        pytest.skip("SQLite stores text in a timestamp column; PostgreSQL refuses it")
    owner = await _account(sessions)
    good = await _issue(engine, owner, T0)
    broken = await _issue(engine, owner, T0 + timedelta(days=1))
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE certificates SET issued_at = 'zzzz-not-a-time' WHERE certificate_hash = :h"),
            {"h": broken.certificate_hash},
        )

    page = await _page(listing, owner)

    assert page == CertificateList((_invalid(broken), _valid(good)), None)


async def test_logs_hold_at_most_a_hash_prefix(
    engine: AsyncEngine,
    sessions: async_sessionmaker[AsyncSession],
    listing: ListAccountCertificates,
    caplog: pytest.LogCaptureFixture,
) -> None:
    owner = await _account(sessions)
    tampered = await _issue(engine, owner)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE certificates SET candidate_name = 'Sentinel Qzx' WHERE certificate_hash = :h"),
            {"h": tampered.certificate_hash},
        )
    with caplog.at_level(logging.DEBUG):
        await _page(listing, owner)
    assert tampered.certificate_hash[:12] in caplog.text
    assert tampered.certificate_hash not in caplog.text
    assert "Sentinel Qzx" not in caplog.text
    assert "Maria Silva" not in caplog.text


async def test_a_storage_failure_propagates_never_an_empty_list() -> None:
    class Down:
        async def owned_page(
            self, account_id: UUID, after: str | None, limit: int
        ) -> OwnedCertificatePage | UnknownCursor:
            raise ConnectionError("database down")

    with pytest.raises(ConnectionError):
        await ListAccountCertificates(Down(), HASHER).list_page(uuid4())


@pytest.mark.parametrize("limit", [0, MAX_PAGE_SIZE + 1])
async def test_the_use_case_refuses_an_unbounded_page(limit: int) -> None:
    class Unreachable:
        async def owned_page(
            self, account_id: UUID, after: str | None, limit: int
        ) -> OwnedCertificatePage | UnknownCursor:
            raise AssertionError("queried")

    with pytest.raises(ValueError, match="limit"):
        await ListAccountCertificates(Unreachable(), HASHER).list_page(uuid4(), limit=limit)


# --- The route ----------------------------------------------------------------------------------------------


@dataclass
class ListApp:
    engine: AsyncEngine
    owner: AsyncClient
    stranger: AsyncClient
    owner_id: UUID


async def _login(client: AsyncClient, outbox: Outbox, email: str) -> UUID:
    await create_verified_account(client, outbox, email)
    assert (await client.post(f"{AUTH}/login", json=creds(email))).status_code == 200
    return UUID((await client.get(f"{AUTH}/session")).json()["id"])


@asynccontextmanager
async def _clients(app: FastAPI) -> AsyncIterator[tuple[AsyncClient, AsyncClient]]:
    async with (
        AsyncClient(
            transport=ASGITransport(app=app, client=("203.0.113.7", 50000)), base_url="http://testserver"
        ) as first,
        AsyncClient(
            transport=ASGITransport(app=app, client=("203.0.113.8", 50000)), base_url="http://testserver"
        ) as second,
    ):
        yield first, second


@pytest.fixture
async def list_app(engine: AsyncEngine) -> AsyncIterator[ListApp]:
    """Real auth on the same database, and the list wired as the composition root wires it."""
    sessions = create_session_factory(engine)
    redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    attempts = RedisAttemptCounter(redis)
    outbox = Outbox()
    auth = make_auth(SqlAccountRepository(sessions), redis, outbox, attempts=attempts)
    listing = ListAccountCertificates(SqlCertificateRepository(sessions, HASHER), HASHER)
    app = create_app(make_settings(), auth=auth, attempts=attempts, account_certificates=listing)
    async with _clients(app) as (owner, stranger):
        owner_id = await _login(owner, outbox, "owner@example.com")
        await _login(stranger, outbox, "stranger@example.com")
        yield ListApp(engine, owner, stranger, owner_id)
    await redis.aclose()


async def test_route_needs_a_login(list_app: ListApp) -> None:
    list_app.owner.cookies.clear()
    response = await list_app.owner.get(LIST)
    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "no-store"


async def test_route_lists_only_the_owners_certificates_with_listed_fields_only(list_app: ListApp) -> None:
    owned = await _issue(list_app.engine, list_app.owner_id, T0, Track.DATA_ENGINEER)
    tampered = await _issue(list_app.engine, list_app.owner_id, T0 + timedelta(days=1))
    async with list_app.engine.begin() as conn:
        await conn.execute(
            text("UPDATE certificates SET reasoning_score = 0 WHERE certificate_hash = :h"),
            {"h": tampered.certificate_hash},
        )

    response = await list_app.owner.get(LIST)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert set(body) == {"items", "nextCursor"}
    assert body["nextCursor"] is None
    first, second = body["items"]
    assert set(first) == INVALID_KEYS
    assert first == {
        "integrity": "invalid",
        "certificateHash": tampered.certificate_hash,
        "assessmentId": str(tampered.record.assessment_id),
    }
    assert set(second) == VALID_KEYS
    assert second["integrity"] == "valid"
    assert second["certificateHash"] == owned.certificate_hash
    assert second["assessmentId"] == str(owned.record.assessment_id)
    assert second["track"] == "data_engineer"
    assert second["issuedAt"] == "2026-12-12T14:03:07Z"  # UTC, whole seconds, as the verify route
    for secret in (owned.salt.hex(), "Maria Silva", "attest.ai/certificate", "salt", "Score"):
        assert secret not in response.text

    stranger = await list_app.stranger.get(LIST)
    assert stranger.status_code == 200
    assert stranger.json() == {"items": [], "nextCursor": None}


async def test_route_pages_with_the_next_cursor(list_app: ListApp) -> None:
    issued = [await _issue(list_app.engine, list_app.owner_id, T0 + timedelta(days=d)) for d in range(3)]
    hashes: list[str] = []
    url = f"{LIST}?limit=2"
    first = (await list_app.owner.get(url)).json()
    hashes += [item["certificateHash"] for item in first["items"]]
    assert first["nextCursor"] is not None
    second = (await list_app.owner.get(LIST, params={"limit": 2, "cursor": first["nextCursor"]})).json()
    hashes += [item["certificateHash"] for item in second["items"]]
    assert second["nextCursor"] is None
    assert hashes == [c.certificate_hash for c in reversed(issued)]


@pytest.mark.parametrize("limit", ["0", str(MAX_PAGE_SIZE + 1), "x"])
async def test_route_refuses_a_limit_out_of_range(list_app: ListApp, limit: str) -> None:
    response = await list_app.owner.get(LIST, params={"limit": limit})
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"
    assert response.json()["error"]["fields"] == ["limit"]
    assert response.headers["Cache-Control"] == "no-store"


async def test_route_refuses_another_accounts_cursor_like_a_malformed_one(list_app: ListApp) -> None:
    owners = await _issue(list_app.engine, list_app.owner_id)
    theirs = await list_app.stranger.get(LIST, params={"cursor": owners.certificate_hash})
    malformed = await list_app.stranger.get(LIST, params={"cursor": "not-a-cursor"})
    for response in (theirs, malformed):
        assert response.status_code == 422
        assert response.json() == {
            "error": {"code": "VALIDATION_ERROR", "message": "Some fields are invalid.", "fields": ["cursor"]}
        }
        assert response.headers["Cache-Control"] == "no-store"


async def test_route_without_a_database_is_unavailable_never_empty(outbox: Outbox) -> None:
    redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    attempts = RedisAttemptCounter(redis)
    async with _engine("sqlite") as accounts_db:
        auth = make_auth(
            SqlAccountRepository(create_session_factory(accounts_db)), redis, outbox, attempts=attempts
        )
        app = create_app(make_settings(), auth=auth, attempts=attempts)
        assert app.state.account_certificates is None
        async with _clients(app) as (client, _):
            await _login(client, outbox, "owner@example.com")
            response = await client.get(LIST)
    await redis.aclose()
    assert response.status_code == 503
    assert error_code(response) == "SERVICE_UNAVAILABLE"
    assert response.headers["Cache-Control"] == "no-store"


async def test_route_storage_failure_is_an_error_never_an_empty_list(list_app: ListApp) -> None:
    class Down:
        async def owned_page(
            self, account_id: UUID, after: str | None, limit: int
        ) -> OwnedCertificatePage | UnknownCursor:
            raise ConnectionError("database down")

    app = list_app.owner._transport.app  # type: ignore[attr-defined]
    app.state.account_certificates = ListAccountCertificates(Down(), HASHER)
    response = await list_app.owner.get(LIST)
    assert response.status_code == 500
    assert error_code(response) == "INTERNAL_ERROR"
    assert response.headers["Cache-Control"] == "no-store"
