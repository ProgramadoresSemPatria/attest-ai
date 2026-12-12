"""The candidate's name on the account (BR-009, ADR 0004): stored, validated, private, copied once at issue.

The store runs on SQLite and, when `ATTEST_TEST_POSTGRES_URL` is set, on PostgreSQL (the `engine` fixture of
`test_certificate_repository.py`). The routes run with real auth, the real name store and the real
certificate store; only the assessment is a fake, since none is stored yet.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.services.certificate_issuance import CertificateIssuance
from src.application.use_cases.candidate_name import CandidateNames, NameRefused, NameSaved
from src.application.use_cases.certificate_issue import IssueCertificate
from src.application.use_cases.certificate_verification import CertificateVerification
from src.domain.entities.account import Account
from src.domain.exceptions.certificate import RecordRule
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.candidate_name_store import SqlCandidateNameStore
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.main import create_app
from tests.certificate_tables import create_certificate_tables
from tests.conftest import Outbox, make_auth, make_settings
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_certificate_issue import FakeAssessments, _passed
from tests.test_certificate_repository import (  # noqa: F401 (pytest fixtures, used by name)
    HASHER,
    _count,
    engine,
    sessions,
)

pytestmark = pytest.mark.anyio

NAME_URL = "/api/v1/account/name"
GENERATE = "/api/v1/certificate/generate"
NOW = datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)


async def _account(sessions: async_sessionmaker[AsyncSession]) -> UUID:  # noqa: F811
    account_id = uuid4()
    added = await SqlAccountRepository(sessions).add(
        Account(
            id=account_id,
            email=f"{account_id.hex}@example.com",
            password_hash="x" * 60,
            email_verified_at=NOW,
            created_at=NOW,
        )
    )
    assert added
    return account_id


# --- The store ----------------------------------------------------------------------------------------------


async def test_an_account_without_a_name_reads_none(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    assert await SqlCandidateNameStore(sessions).get_name(await _account(sessions)) is None


async def test_the_store_keeps_each_accounts_name_apart(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    store = SqlCandidateNameStore(sessions)
    ana, bruno = await _account(sessions), await _account(sessions)
    assert await store.set_name(ana, "Ana Souza")
    assert await store.set_name(bruno, "Bruno Lima")
    assert await store.set_name(ana, "Ana Souza Lima")

    assert await store.get_name(ana) == "Ana Souza Lima"
    assert await store.get_name(bruno) == "Bruno Lima"
    assert await store.get_name(uuid4()) is None


async def test_the_store_writes_nothing_for_an_unknown_account(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    assert await SqlCandidateNameStore(sessions).set_name(uuid4(), "Ana Souza") is False


async def test_the_longest_allowed_name_round_trips(sessions: async_sessionmaker[AsyncSession]) -> None:  # noqa: F811
    store = SqlCandidateNameStore(sessions)
    account_id = await _account(sessions)
    long_name = "Ã" * 120  # 120 code points, 240 UTF-8 bytes: the column counts characters
    assert await CandidateNames(store).save(account_id, long_name) == NameSaved(long_name)
    assert await store.get_name(account_id) == long_name


# --- Validation ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["Ana Souza", "José da Silva", "Zoë O'Brien-Smith", "مريم الحسن", "李小龍", "A"]
)
async def test_a_valid_name_is_saved_exactly_as_sent(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    name: str,
) -> None:
    store = SqlCandidateNameStore(sessions)
    account_id = await _account(sessions)
    assert await CandidateNames(store).save(account_id, name) == NameSaved(name)
    assert await store.get_name(account_id) == name


@pytest.mark.parametrize(
    ("name", "rule"),
    [
        ("", RecordRule.LENGTH),
        ("A" * 121, RecordRule.LENGTH),
        (" Ana", RecordRule.SPACING),
        ("Ana ", RecordRule.SPACING),
        ("Ana  Souza", RecordRule.SPACING),
        ("Ana\x07Souza", RecordRule.CONTROL_CHARACTER),
        ("Ana\nSouza", RecordRule.CONTROL_CHARACTER),
        ("Jose\u0301", RecordRule.NORMALIZATION),  # not NFC: never normalized for the candidate
        ("Ana\u202eazuoS", RecordRule.CHARACTER),  # a bidi override would reorder the certificate
        ("Ana\ud800", RecordRule.ENCODING),
        (42, RecordRule.TYPE),
    ],
)
async def test_an_invalid_name_is_refused_with_its_rule_and_the_old_one_is_kept(
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    name: object,
    rule: RecordRule,
) -> None:
    store = SqlCandidateNameStore(sessions)
    account_id = await _account(sessions)
    names = CandidateNames(store)
    assert await names.save(account_id, "Ana Souza") == NameSaved("Ana Souza")

    assert await names.save(account_id, name) == NameRefused(rule)
    assert await store.get_name(account_id) == "Ana Souza"


# --- The routes, and issue with the real name store ---------------------------------------------------------


@dataclass
class NameApp:
    client: AsyncClient
    assessments: FakeAssessments
    store: SqlCandidateNameStore
    sessions: async_sessionmaker[AsyncSession]

    async def login(self, outbox: Outbox, email: str) -> UUID:
        await create_verified_account(self.client, outbox, email)
        assert (await self.client.post(f"{AUTH}/login", json=creds(email))).status_code == 200
        return UUID((await self.client.get(f"{AUTH}/session")).json()["id"])

    def own_assessment(self, owner: UUID) -> UUID:
        assessment = _passed(account_id=owner)
        self.assessments.by_id[assessment.assessment_id] = assessment
        return assessment.assessment_id


@pytest.fixture
async def name_app(outbox: Outbox) -> AsyncIterator[NameApp]:
    db = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with db.begin() as conn:
        await conn.run_sync(create_certificate_tables)
    redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)
    attempts = RedisAttemptCounter(redis)
    db_sessions = create_session_factory(db)
    store = SqlCandidateNameStore(db_sessions)
    certificates = SqlCertificateRepository(db_sessions, HASHER)
    assessments = FakeAssessments()
    app = create_app(
        make_settings(),
        auth=make_auth(SqlAccountRepository(db_sessions), redis, outbox, attempts=attempts),
        attempts=attempts,
        candidate_names=CandidateNames(store),
        certificate_issue=IssueCertificate(
            assessments, store, CertificateIssuance(certificates, HASHER, lambda: NOW)
        ),
        certificate_verification=CertificateVerification(certificates, HASHER),
    )
    transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield NameApp(client, assessments, store, db_sessions)
    await redis.aclose()
    await db.dispose()


async def test_name_routes_need_a_login(name_app: NameApp) -> None:
    assert (await name_app.client.get(NAME_URL)).status_code == 401
    response = await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})
    assert response.status_code == 401
    assert error_code(response) == "UNAUTHENTICATED"


async def test_a_candidate_saves_and_reads_their_own_name(name_app: NameApp, outbox: Outbox) -> None:
    await name_app.login(outbox, "ana@example.com")
    assert (await name_app.client.get(NAME_URL)).json() == {"name": None}

    saved = await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})
    read = await name_app.client.get(NAME_URL)

    assert saved.status_code == 200
    assert saved.json() == read.json() == {"name": "Ana Souza"}
    for response in (saved, read):
        assert response.headers["cache-control"] == "no-store"


async def test_a_refused_name_names_the_rule_never_the_name(name_app: NameApp, outbox: Outbox) -> None:
    await name_app.login(outbox, "ana@example.com")
    await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})

    response = await name_app.client.put(NAME_URL, json={"name": "SENTINEL\x07NAME"})

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "INVALID_CANDIDATE_NAME",
            "message": "This name cannot appear on a certificate; check the rule and try again.",
            "rule": "control_character",
        }
    }
    assert response.headers["cache-control"] == "no-store"
    assert (await name_app.client.get(NAME_URL)).json() == {"name": "Ana Souza"}


@pytest.mark.parametrize(
    "body",
    [{}, {"name": None}, {"name": "Ana Souza", "accountId": str(uuid4())}, {"name": "A" * 481}],
)
async def test_the_name_body_takes_only_a_name(
    name_app: NameApp, outbox: Outbox, body: dict[str, object]
) -> None:
    await name_app.login(outbox, "ana@example.com")
    response = await name_app.client.put(NAME_URL, json=body)
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"


async def test_a_foreign_origin_cannot_change_the_name(name_app: NameApp, outbox: Outbox) -> None:
    await name_app.login(outbox, "ana@example.com")
    response = await name_app.client.put(
        NAME_URL, json={"name": "Someone Else"}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
    assert (await name_app.client.get(NAME_URL)).json() == {"name": None}


async def test_one_account_never_sees_anothers_name(name_app: NameApp, outbox: Outbox) -> None:
    await name_app.login(outbox, "ana@example.com")
    await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})
    name_app.client.cookies.clear()

    await name_app.login(outbox, "bruno@example.com")
    assert (await name_app.client.get(NAME_URL)).json() == {"name": None}


async def test_a_legacy_account_without_a_name_is_asked_for_one_at_issue(
    name_app: NameApp, outbox: Outbox
) -> None:
    owner = await name_app.login(outbox, "ana@example.com")
    response = await name_app.client.post(
        GENERATE, json={"assessmentId": str(name_app.own_assessment(owner))}
    )
    assert response.status_code == 409
    assert error_code(response) == "CANDIDATE_NAME_REQUIRED"
    assert await _count(name_app.sessions) == 0


async def test_an_issued_certificate_keeps_the_name_it_copied(name_app: NameApp, outbox: Outbox) -> None:
    owner = await name_app.login(outbox, "ana@example.com")
    assessment_id = str(name_app.own_assessment(owner))
    await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})

    issued = await name_app.client.post(GENERATE, json={"assessmentId": assessment_id})
    assert issued.status_code == 201
    assert issued.json()["certificate"]["candidateName"] == "Ana Souza"

    renamed = await name_app.client.put(NAME_URL, json={"name": "Ana Souza Lima"})
    assert renamed.status_code == 200
    again = await name_app.client.post(GENERATE, json={"assessmentId": assessment_id})
    public = await name_app.client.get(f"/api/v1/certificate/{issued.json()['certificateHash']}")

    assert again.status_code == 200
    assert again.json() == issued.json()
    assert public.json()["status"] == "valid"
    assert public.json()["certificate"]["candidateName"] == "Ana Souza"
    assert await _count(name_app.sessions) == 1


async def test_a_legacy_invalid_name_gets_an_answer_the_candidate_can_act_on(
    name_app: NameApp, outbox: Outbox, caplog: pytest.LogCaptureFixture
) -> None:
    owner = await name_app.login(outbox, "ana@example.com")
    assessment_id = str(name_app.own_assessment(owner))
    # Saved before the rules applied: written straight to the store, bypassing the name route.
    assert await name_app.store.set_name(owner, "SENTINEL  NAME ")

    with caplog.at_level(logging.DEBUG):
        refused = await name_app.client.post(GENERATE, json={"assessmentId": assessment_id})

    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "CANDIDATE_NAME_NOT_CERTIFIABLE"
    assert refused.json()["error"]["rule"] == "spacing"
    assert "SENTINEL" not in refused.text
    assert "SENTINEL" not in caplog.text
    assert refused.headers["cache-control"] == "no-store"
    assert await _count(name_app.sessions) == 0

    assert (await name_app.client.put(NAME_URL, json={"name": "Ana Souza"})).status_code == 200
    issued = await name_app.client.post(GENERATE, json={"assessmentId": assessment_id})
    assert issued.status_code == 201
    assert issued.json()["certificate"]["candidateName"] == "Ana Souza"


async def test_name_routes_answer_503_without_a_database(client: AsyncClient, outbox: Outbox) -> None:
    """The default test app injects auth but has no database URL, so no name store is wired."""
    await create_verified_account(client, outbox, "ana@example.com")
    assert (await client.post(f"{AUTH}/login", json=creds("ana@example.com"))).status_code == 200
    response = await client.put(NAME_URL, json={"name": "Ana Souza"})
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
