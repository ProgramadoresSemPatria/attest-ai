"""`GET /api/v1/certificate/{certificate_hash}`: public certificate verification over HTTP (BR-008, BR-009).

Each storage-backed test runs on SQLite in memory, and again on PostgreSQL when `ATTEST_TEST_POSTGRES_URL`
names a local server, in a database created and dropped for that test. The app is the real one from
`create_app`, with the real repository and hasher; certificates are stored through the repository's checked
write, and corruption is written straight to the table, past it.
"""

import dataclasses
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import delete, event, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

import src.main
from src.application.dto.certificate_verification import VerificationNotFound
from src.application.ports.certificate_repository import CertificateStored
from src.application.use_cases.certificate_verification import CertificateVerification
from src.domain.entities.certificate import StoredCertificate
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher, compute_certificate_hash
from src.infrastructure.cryptography.certificate_hash import _canonical_bytes as canonical_bytes
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import CertificateRow
from src.main import create_app
from tests.conftest import FRONTEND_ORIGIN, make_settings
from tests.test_certificate_hash import V1_DIGEST, V1_RECORD, V1_SALT, V2_DIGEST
from tests.test_certificate_repository import (
    GOLDEN,
    POSTGRES,
    SENTINEL_NAME,
    V1,
    _postgres_engine,
    _sqlite_engine,
    _with_tables,
)

pytestmark = pytest.mark.anyio

HASHER = Sha256CertificateHasher()
ROUTE = "/api/v1/certificate/{}"
SUMMARY_KEYS = {
    "candidateName",
    "track",
    "issuedAt",
}
NOT_FOUND_BODY = {"error": {"code": "NOT_FOUND", "message": "Not found."}}
INVALID_BODY = {"status": "invalid"}


@pytest.fixture(params=["sqlite", POSTGRES])
async def engine(request: pytest.FixtureRequest) -> AsyncIterator[AsyncEngine]:
    if request.param == "sqlite":
        context = _sqlite_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    else:
        context = _postgres_engine()
    async for created in _with_tables(context):
        yield created


@pytest.fixture
def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return create_session_factory(engine)


@pytest.fixture
def repository(sessions: async_sessionmaker[AsyncSession]) -> SqlCertificateRepository:
    return SqlCertificateRepository(sessions, HASHER)


@pytest.fixture
async def http(repository: SqlCertificateRepository) -> AsyncIterator[AsyncClient]:
    app = create_app(make_settings(), certificate_verification=CertificateVerification(repository, HASHER))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client


async def _store(repository: SqlCertificateRepository, certificate: StoredCertificate) -> None:
    assert isinstance(await repository.add_once(certificate), CertificateStored)


async def _tamper(sessions: async_sessionmaker[AsyncSession], **values: object) -> None:
    async with sessions.begin() as session:
        await session.execute(update(CertificateRow).values(**values))


def _statements(engine: AsyncEngine) -> list[str]:
    executed: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_: object) -> None:
        executed.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    return executed


def _server_log(caplog: pytest.LogCaptureFixture) -> str:
    """Every captured line but the test clients': httpx (and Starlette's TestClient, as `httpx2`) logs each
    request URL, as an access log would."""
    server = [r for r in caplog.records if not r.name.startswith("httpx")]
    return "\n".join(f"{r.name} {r.getMessage()} {r.args!r}" for r in server)


def _assert_no_store(response: Response) -> None:
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


def _assert_not_found(response: Response) -> None:
    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    _assert_no_store(response)


# --- Valid --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("stored", GOLDEN)
async def test_golden_vectors_answer_valid_with_the_public_summary(
    repository: SqlCertificateRepository, http: AsyncClient, stored: StoredCertificate
) -> None:
    await _store(repository, stored)

    response = await http.get(ROUTE.format(stored.certificate_hash))

    record = stored.record
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {
        "status": "valid",
        "certificate": {
            "candidateName": record.candidate_name,
            "track": record.track.value,
            "issuedAt": record.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    }
    _assert_no_store(response)


async def test_reference_vector_body_is_exact(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    await _store(repository, V1)

    response = await http.get(ROUTE.format(V1_DIGEST))

    # Literal ADR 0004 values; raw bytes catch key order or format changes (no scores, BR-009).
    assert response.content == (
        b'{"status":"valid","certificate":{"candidateName":"Maria Silva","track":"data_engineer",'
        b'"issuedAt":"2026-12-12T14:03:07Z"}}'
    )


async def test_valid_answer_holds_exactly_the_public_fields(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    await _store(repository, V1)

    body = (await http.get(ROUTE.format(V1_DIGEST))).json()

    assert set(body) == {"status", "certificate"}
    assert set(body["certificate"]) == SUMMARY_KEYS
    text_body = str(body)
    for private in (
        V1_SALT.hex(),
        str(V1_RECORD.assessment_id),
        V1_RECORD.assessment_id.hex,
        V1_RECORD.format,
        V1_DIGEST,
    ):
        assert private not in text_body


async def test_anonymous_access_needs_no_session_and_ignores_cookies_and_origin(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    await _store(repository, V1)

    anonymous = await http.get(ROUTE.format(V1_DIGEST))
    with_junk = await http.get(
        ROUTE.format(V1_DIGEST),
        headers={
            "Cookie": "attest_access=not-a-token; attest_refresh=not-a-token",
            "Origin": "https://elsewhere.example",
            "Authorization": "Bearer nothing",
        },
    )

    assert anonymous.status_code == with_junk.status_code == 200
    assert anonymous.json() == with_junk.json()
    assert anonymous.json()["status"] == "valid"


async def test_name_refused_only_at_issue_answers_valid(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    record = dataclasses.replace(V1_RECORD, candidate_name="Maria  Silva")
    digest = compute_certificate_hash(canonical_bytes(record), V1_SALT)
    await _store(repository, StoredCertificate(record=record, certificate_hash=digest, salt=V1_SALT))

    body = (await http.get(ROUTE.format(digest))).json()

    assert body["status"] == "valid"
    assert body["certificate"]["candidateName"] == "Maria  Silva"


# --- Invalid ------------------------------------------------------------------------------------------------


TAMPERED = [
    pytest.param({"assessment_id": UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abd")}, id="assessment_id"),
    pytest.param({"candidate_name": "Maria Silvb"}, id="candidate_name"),
    pytest.param({"independence_score": 92}, id="independence_score"),
    pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 8, tzinfo=UTC)}, id="issued_at"),
    pytest.param({"reasoning_score": 75}, id="reasoning_score"),
    pytest.param({"technical_score": 88}, id="technical_score"),
    pytest.param({"track": "ai_engineer"}, id="track"),
    pytest.param({"format": "attest.ai/certificate/v2"}, id="format"),
    pytest.param({"salt": bytes([0x01]) + V1_SALT[1:]}, id="salt"),
    pytest.param({"candidate_name": "Maria\x07Silva"}, id="control-character"),
    pytest.param({"track": "astronaut"}, id="unknown-track"),
]


@pytest.mark.parametrize("values", TAMPERED)
async def test_tampered_certificate_answers_invalid_with_no_data(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    http: AsyncClient,
    values: dict[str, object],
) -> None:
    await _store(repository, V1)
    await _tamper(sessions, **values)

    response = await http.get(ROUTE.format(V1_DIGEST))

    assert response.status_code == 200
    assert response.json() == INVALID_BODY
    _assert_no_store(response)
    assert b"Maria" not in response.content


async def test_requested_identifier_is_checked_not_the_stored_one(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    http: AsyncClient,
) -> None:
    # The row is moved under another identifier: found by it, but V1's record and salt do not recompute to it.
    await _store(repository, V1)
    await _tamper(sessions, certificate_hash=V2_DIGEST)

    moved = await http.get(ROUTE.format(V2_DIGEST))
    original = await http.get(ROUTE.format(V1_DIGEST))

    assert moved.status_code == 200
    assert moved.json() == INVALID_BODY
    _assert_not_found(original)


# --- Not found ----------------------------------------------------------------------------------------------


async def test_unknown_identifier_answers_404(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    await _store(repository, V1)

    _assert_not_found(await http.get(ROUTE.format(V2_DIGEST)))


@pytest.mark.parametrize(
    "path_segment",
    [
        pytest.param(V1_DIGEST.upper(), id="uppercase"),
        pytest.param(V1_DIGEST[:-1], id="63-chars"),
        pytest.param(V1_DIGEST + "0", id="65-chars"),
        pytest.param("g" * 64, id="non-hex"),
        pytest.param("%20" + V1_DIGEST[1:], id="encoded-space"),
        pytest.param(V1_DIGEST + "%0A", id="encoded-newline"),
        pytest.param(V1_DIGEST + "%00", id="encoded-nul"),
        pytest.param("x", id="one-char"),
        pytest.param("%EF%BC%90" * 64, id="fullwidth-digits"),
    ],
)
async def test_malformed_identifier_answers_404_without_a_query(
    engine: AsyncEngine, repository: SqlCertificateRepository, http: AsyncClient, path_segment: str
) -> None:
    await _store(repository, V1)
    executed = _statements(engine)

    response = await http.get(ROUTE.format(path_segment))

    _assert_not_found(response)  # the catalog's 404, never the framework's 422
    assert executed == []


async def test_identifier_reaches_the_use_case_unchanged(
    repository: SqlCertificateRepository, http: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    async def spy(self: CertificateVerification, certificate_hash: str) -> VerificationNotFound:
        seen.append(certificate_hash)
        return VerificationNotFound()

    monkeypatch.setattr(CertificateVerification, "verify", spy)

    await http.get(ROUTE.format(V1_DIGEST.upper()))
    await http.get(ROUTE.format("%20" + V1_DIGEST))

    assert seen == [V1_DIGEST.upper(), " " + V1_DIGEST]


async def test_deleted_certificate_answers_404(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    http: AsyncClient,
) -> None:
    await _store(repository, V1)
    assert (await http.get(ROUTE.format(V1_DIGEST))).status_code == 200

    async with sessions.begin() as session:
        await session.execute(delete(CertificateRow))

    _assert_not_found(await http.get(ROUTE.format(V1_DIGEST)))


# --- Failures and diagnostics -------------------------------------------------------------------------------


async def test_storage_failure_answers_the_generic_500_and_logs_no_identifier(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    http: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _store(repository, V1)
    async with sessions.begin() as session:
        await session.execute(text("DROP TABLE certificates"))
    caplog.set_level(logging.DEBUG)

    response = await http.get(ROUTE.format(V1_DIGEST))

    assert response.status_code == 500
    _assert_no_store(response)
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Something went wrong, try again shortly."}
    }
    logged = _server_log(caplog)
    # The route template, never the path (the crash log's rule).
    assert "Unhandled error on GET /certificate/{certificate_hash}" in logged
    assert V1_DIGEST not in logged
    assert V1_DIGEST[:13] not in logged


async def test_no_answer_or_log_line_holds_private_values(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    http: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    salt = bytes(range(0x40, 0x60))
    record = dataclasses.replace(
        V1_RECORD, candidate_name=SENTINEL_NAME, assessment_id=UUID("5e171e15-0d1a-4b2c-8d3e-4f5a6b7c8d9e")
    )
    digest = compute_certificate_hash(canonical_bytes(record), salt)
    await _store(repository, StoredCertificate(record=record, certificate_hash=digest, salt=salt))
    caplog.set_level(logging.DEBUG)

    valid = await http.get(ROUTE.format(digest))
    await _tamper(sessions, technical_score=1)
    invalid = await http.get(ROUTE.format(digest))
    unknown = await http.get(ROUTE.format(digest[::-1]))

    assert valid.json()["certificate"]["candidateName"] == SENTINEL_NAME
    private = (salt.hex(), repr(salt), str(record.assessment_id), record.assessment_id.hex, digest)
    for answer in (valid, invalid, unknown):
        for value in private:
            assert value not in answer.text
    assert SENTINEL_NAME not in invalid.text
    assert SENTINEL_NAME not in unknown.text
    logged = _server_log(caplog)
    for value in (*private, digest[::-1], SENTINEL_NAME):
        assert value not in logged


# --- Wiring -------------------------------------------------------------------------------------------------


def test_without_a_database_the_route_answers_503() -> None:
    with TestClient(create_app(make_settings())) as client:
        response = client.get(ROUTE.format(V1_DIGEST))

    assert response.status_code == 503
    _assert_no_store(response)
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_composition_root_wires_the_real_adapters_on_one_engine() -> None:
    # Nothing connects: engines and Redis clients are lazy, and no request is made.
    settings = make_settings(
        database_url="postgresql+asyncpg://user:pw@127.0.0.1:1/none", redis_url="redis://127.0.0.1:1/0"
    )
    app = create_app(settings)

    verification = app.state.certificate_verification
    assert type(verification) is CertificateVerification
    certificates = verification._certificates
    assert type(certificates) is SqlCertificateRepository
    assert type(verification._hasher) is Sha256CertificateHasher
    assert certificates._hasher is verification._hasher
    # The same engine, so one pool, behind auth and verification.
    auth_bind = app.state.auth._accounts._sessions.kw["bind"]
    assert certificates._sessions.kw["bind"] is auth_bind


def test_verification_is_wired_even_when_auth_is_off() -> None:
    # Prod without an e-mail provider turns auth off (503); the public route needs only the database.
    settings = make_settings(environment="dev", database_url="postgresql+asyncpg://user:pw@127.0.0.1:1/none")
    app = create_app(settings)

    assert app.state.auth is None
    assert type(app.state.certificate_verification) is CertificateVerification


def test_openapi_documents_the_route_and_only_the_public_fields() -> None:
    schema = create_app(make_settings()).openapi()

    operation = schema["paths"]["/api/v1/certificate/{certificate_hash}"]["get"]
    assert "security" not in operation
    assert set(operation["responses"]) >= {"200", "404"}
    summary = schema["components"]["schemas"]["CertificateSummaryResponse"]
    assert set(summary["properties"]) == SUMMARY_KEYS
    assert set(schema["components"]["schemas"]["InvalidCertificateResponse"]["properties"]) == {"status"}


def test_post_is_not_allowed_and_cross_site_post_is_refused() -> None:
    with TestClient(create_app(make_settings())) as client:
        same_site = client.post(ROUTE.format(V1_DIGEST), headers={"Origin": FRONTEND_ORIGIN})
        cross_site = client.post(ROUTE.format(V1_DIGEST), headers={"Origin": "https://elsewhere.example"})

    assert same_site.status_code == 405
    assert cross_site.status_code == 403


def test_no_store_opt_in_stays_with_its_request() -> None:
    # Other routes answer as before: an unmatched path, or the health check after a certificate request.
    with TestClient(create_app(make_settings())) as client:
        certificate = client.get(ROUTE.format(V1_DIGEST))
        unmatched = client.get("/api/v1/certificate/a/b")
        health = client.get("/health")

    assert certificate.headers["cache-control"] == "no-store"
    assert unmatched.status_code == 404
    assert "cache-control" not in unmatched.headers
    assert "cache-control" not in health.headers


# --- Engine lifecycle ---------------------------------------------------------------------------------------

UNREACHABLE_DB = "postgresql+asyncpg://user:pw@127.0.0.1:1/none"  # nothing listens on port 1: refused at once
REDIS = "redis://127.0.0.1:1/0"


class EngineSpy:
    """Counts engines the composition root creates and each engine's `dispose` calls."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.created: list[AsyncEngine] = []
        self.disposed: list[int] = []
        real_create = src.main.create_engine
        real_dispose = AsyncEngine.dispose

        def create(url: str) -> AsyncEngine:
            engine = real_create(url)
            self.created.append(engine)
            return engine

        async def dispose(engine: AsyncEngine, close: bool = True) -> None:
            self.disposed.append(id(engine))
            await real_dispose(engine, close)

        monkeypatch.setattr(src.main, "create_engine", create)
        monkeypatch.setattr(AsyncEngine, "dispose", dispose)

    def disposed_once_each(self) -> bool:
        return sorted(self.disposed) == sorted(id(engine) for engine in self.created)


def _unused_verification() -> CertificateVerification:
    """Injected only to be found in place: no request reaches it."""
    return CertificateVerification(object(), HASHER)  # type: ignore[arg-type]


@pytest.fixture
def engines(monkeypatch: pytest.MonkeyPatch) -> EngineSpy:
    return EngineSpy(monkeypatch)


def test_auth_and_verification_share_one_engine_disposed_once_at_shutdown(engines: EngineSpy) -> None:
    app = create_app(make_settings(database_url=UNREACHABLE_DB, redis_url=REDIS))
    with TestClient(app):
        assert len(engines.created) == 1
        assert engines.disposed == []
        [engine] = engines.created
        assert app.state.auth._accounts._sessions.kw["bind"] is engine
        assert app.state.certificate_verification._certificates._sessions.kw["bind"] is engine

    assert engines.disposed_once_each()


def test_auth_off_verification_on_one_engine_disposed_once(engines: EngineSpy) -> None:
    # No Redis: auth answers 503, the public route still has its database.
    app = create_app(make_settings(database_url=UNREACHABLE_DB))
    with TestClient(app):
        assert app.state.auth is None
        assert type(app.state.certificate_verification) is CertificateVerification
        assert len(engines.created) == 1

    assert engines.disposed_once_each()


def test_no_database_url_creates_no_engine(engines: EngineSpy) -> None:
    with TestClient(create_app(make_settings(redis_url=REDIS))) as client:
        assert client.get(ROUTE.format(V1_DIGEST)).status_code == 503

    assert engines.created == []
    assert engines.disposed == []


def test_injected_use_cases_create_no_engine(engines: EngineSpy) -> None:
    app = create_app(
        make_settings(database_url=UNREACHABLE_DB, redis_url=REDIS),
        auth=object(),  # type: ignore[arg-type]  # any stand-in: only its presence matters here
        certificate_verification=_unused_verification(),
        certificate_issue=object(),  # type: ignore[arg-type]
        candidate_names=object(),  # type: ignore[arg-type]
        assessments=object(),  # type: ignore[arg-type]
        account_certificates=object(),  # type: ignore[arg-type]
    )
    with TestClient(app):
        pass

    assert engines.created == []
    assert engines.disposed == []


def test_injected_verification_leaves_one_engine_for_auth_only(engines: EngineSpy) -> None:
    injected = _unused_verification()
    app = create_app(
        make_settings(database_url=UNREACHABLE_DB, redis_url=REDIS), certificate_verification=injected
    )
    with TestClient(app):
        assert app.state.certificate_verification is injected
        assert len(engines.created) == 1

    assert engines.disposed_once_each()


def test_unreachable_database_answers_500_no_store_and_shuts_down_cleanly(
    engines: EngineSpy, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with TestClient(create_app(make_settings(database_url=UNREACHABLE_DB))) as client:
        response = client.get(ROUTE.format(V1_DIGEST))

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    _assert_no_store(response)
    assert V1_DIGEST not in _server_log(caplog)
    assert len(engines.created) == 1
    assert engines.disposed_once_each()


async def test_public_verification_omits_all_scores_br_009(
    repository: SqlCertificateRepository, http: AsyncClient
) -> None:
    """BR-009: scores stay in the stored canonical record and hash, never in the public API response."""
    await _store(repository, V1)
    response = await http.get(ROUTE.format(V1_DIGEST))
    assert response.status_code == 200
    body = response.json()
    assert set(body["certificate"]) == {"candidateName", "track", "issuedAt"}
    raw = response.text
    forbidden_values = (
        "technicalScore",
        "reasoningScore",
        "independenceScore",
        "finalScore",
        "87",
        "74",
        "91",
    )
    for forbidden in forbidden_values:
        assert forbidden not in raw, f"score leaked in public verification response: {forbidden}"
