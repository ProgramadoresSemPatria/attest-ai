"""Certificate verification on the real repository (ADR 0004, BR-008, BR-009).

Each test runs on SQLite in memory, and again on PostgreSQL when `ATTEST_TEST_POSTGRES_URL` names a local
server, in a database created and dropped for that test (`tests/disposable_postgres.py`). Certificates are
stored through the repository's own checked write; corruption is then written straight to the table with an
UPDATE, past the repository, which is the only way tampered data reaches storage.
"""

import dataclasses
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import delete, event, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

from src.application.dto.certificate_verification import (
    PublicCertificateSummary,
    VerificationInvalid,
    VerificationNotFound,
    VerificationValid,
)
from src.application.ports.certificate_repository import CertificateStored
from src.application.use_cases.certificate_verification import CertificateVerification
from src.domain.entities.certificate import StoredCertificate
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher, compute_certificate_hash
from src.infrastructure.cryptography.certificate_hash import _canonical_bytes as canonical_bytes
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import CertificateRow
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
def verification(repository: SqlCertificateRepository) -> CertificateVerification:
    return CertificateVerification(repository, HASHER)


async def _store(repository: SqlCertificateRepository, certificate: StoredCertificate) -> None:
    assert isinstance(await repository.add_once(certificate), CertificateStored)


async def _tamper(sessions: async_sessionmaker[AsyncSession], **values: Any) -> None:
    """Change the stored row straight in the table: the repository has no update, on purpose."""
    async with sessions.begin() as session:
        await session.execute(update(CertificateRow).values(**values))


def _statements(engine: AsyncEngine) -> list[str]:
    executed: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_: object) -> None:
        executed.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    return executed


@pytest.mark.parametrize("stored", GOLDEN)
async def test_stored_golden_vectors_verify(
    repository: SqlCertificateRepository, verification: CertificateVerification, stored: StoredCertificate
) -> None:
    await _store(repository, stored)

    result = await verification.verify(stored.certificate_hash)

    record = stored.record
    assert result == VerificationValid(
        PublicCertificateSummary(
            candidate_name=record.candidate_name,
            track=record.track,
            issued_at=record.issued_at,
            technical_score=record.technical_score,
            reasoning_score=record.reasoning_score,
            independence_score=record.independence_score,
        )
    )


async def test_read_back_values_keep_their_exact_types(
    repository: SqlCertificateRepository, verification: CertificateVerification
) -> None:
    await _store(repository, V1)

    result = await verification.verify(V1_DIGEST)

    assert isinstance(result, VerificationValid)
    summary = result.summary
    assert type(summary.candidate_name) is str
    assert type(summary.track) is Track
    assert type(summary.issued_at) is datetime
    assert summary.issued_at.utcoffset() is not None
    assert summary.issued_at == datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
    for score in (summary.technical_score, summary.reasoning_score, summary.independence_score):
        assert type(score) is int


async def test_unknown_identifier_is_not_found(
    repository: SqlCertificateRepository, verification: CertificateVerification
) -> None:
    await _store(repository, V1)

    assert await verification.verify(V2_DIGEST) == VerificationNotFound()


@pytest.mark.parametrize("identifier", [V1_DIGEST.upper(), V1_DIGEST[:-1], "", " " + V1_DIGEST[1:]])
async def test_malformed_identifier_runs_no_query(
    engine: AsyncEngine,
    repository: SqlCertificateRepository,
    verification: CertificateVerification,
    identifier: str,
) -> None:
    await _store(repository, V1)
    executed = _statements(engine)

    assert await verification.verify(identifier) == VerificationNotFound()
    assert executed == []


TAMPERED_COLUMNS = [
    pytest.param({"assessment_id": UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abd")}, id="assessment_id"),
    pytest.param({"candidate_name": "Maria Silvb"}, id="candidate_name"),
    pytest.param({"independence_score": 92}, id="independence_score"),
    pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 8, tzinfo=UTC)}, id="issued_at"),
    pytest.param({"reasoning_score": 75}, id="reasoning_score"),
    pytest.param({"technical_score": 88}, id="technical_score"),
    pytest.param({"track": "ai_engineer"}, id="track"),
    pytest.param({"format": "attest.ai/certificate/v2"}, id="format-unsupported"),
    pytest.param({"salt": bytes([0x01]) + V1_SALT[1:]}, id="salt-one-byte"),
]


@pytest.mark.parametrize("values", TAMPERED_COLUMNS)
async def test_tampered_row_is_invalid(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    verification: CertificateVerification,
    values: dict[str, Any],
) -> None:
    await _store(repository, V1)
    await _tamper(sessions, **values)

    assert await verification.verify(V1_DIGEST) == VerificationInvalid()


@pytest.mark.parametrize(
    "values",
    [
        pytest.param({"candidate_name": "Maria\x07Silva"}, id="control-character"),
        pytest.param({"candidate_name": "Mariá"}, id="not-nfc"),
        pytest.param({"track": "astronaut"}, id="unknown-track"),
        pytest.param({"assessment_id": UUID("3f1c9e2a-7b4d-1c8e-9a12-5d6e7f809abc")}, id="uuid-v1"),
        pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 7, 500, tzinfo=UTC)}, id="microseconds"),
    ],
)
async def test_structurally_broken_row_is_invalid(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    verification: CertificateVerification,
    values: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _store(repository, V1)
    await _tamper(sessions, **values)
    caplog.set_level(logging.DEBUG)

    assert await verification.verify(V1_DIGEST) == VerificationInvalid()
    # The application's own lines only: aiosqlite logs every bound value at DEBUG, outside this code.
    text_logged = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("src."))
    assert "outcome=invalid" in text_logged
    assert V1_DIGEST not in text_logged
    assert "Maria" not in text_logged


async def test_name_refused_only_at_issue_verifies_from_storage(
    repository: SqlCertificateRepository, verification: CertificateVerification
) -> None:
    # Storage checks structure only, as verification does: an issue-only name rule never makes it invalid.
    record = dataclasses.replace(V1_RECORD, candidate_name="Maria  Silva")
    sealed_hash = compute_certificate_hash(canonical_bytes(record), V1_SALT)
    await _store(repository, StoredCertificate(record=record, certificate_hash=sealed_hash, salt=V1_SALT))

    result = await verification.verify(sealed_hash)

    assert isinstance(result, VerificationValid)
    assert result.summary.candidate_name == "Maria  Silva"


async def test_deleted_row_answers_not_found(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    verification: CertificateVerification,
) -> None:
    # Not a removal (not built): only shows a result is not permanent, so a cache must expire it.
    await _store(repository, V1)
    assert isinstance(await verification.verify(V1_DIGEST), VerificationValid)

    async with sessions.begin() as session:
        await session.execute(delete(CertificateRow))

    assert await verification.verify(V1_DIGEST) == VerificationNotFound()


async def test_storage_failure_propagates_instead_of_a_verdict(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    verification: CertificateVerification,
) -> None:
    await _store(repository, V1)
    async with sessions.begin() as session:
        await session.execute(text("DROP TABLE certificates"))

    with pytest.raises(DBAPIError):
        await verification.verify(V1_DIGEST)


async def test_logs_never_hold_bound_values_at_debug(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    verification: CertificateVerification,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Synthetic sentinels through the real driver, with every logger at DEBUG: what a driver traces with its
    # bound values (aiosqlite does, at DEBUG) must never hold the identifier, the salt or a record field.
    salt = bytes(range(0x40, 0x60))
    record = dataclasses.replace(
        V1_RECORD, candidate_name=SENTINEL_NAME, assessment_id=UUID("5e171e15-0d1a-4b2c-8d3e-4f5a6b7c8d9e")
    )
    digest = compute_certificate_hash(canonical_bytes(record), salt)
    caplog.set_level(logging.DEBUG)

    await _store(repository, StoredCertificate(record=record, certificate_hash=digest, salt=salt))
    assert isinstance(await verification.verify(digest), VerificationValid)
    await _tamper(sessions, technical_score=1)
    assert await verification.verify(digest) == VerificationInvalid()
    assert await verification.verify(digest[::-1]) == VerificationNotFound()

    logged = "\n".join(f"{r.name} {r.getMessage()} {r.args!r}" for r in caplog.records)
    for secret in (digest, digest[::-1], salt.hex(), repr(salt), SENTINEL_NAME, str(record.assessment_id)):
        assert secret not in logged
    # Only the driver trace is held back: the application's own DEBUG and WARNING lines still arrive.
    prefix = digest[:12]
    application = [(r.levelno, r.getMessage()) for r in caplog.records if r.name.startswith("src.")]
    assert (logging.DEBUG, f"certificate verification: outcome=valid id_prefix={prefix}") in application
    assert (
        logging.WARNING,
        f"certificate verification: outcome=invalid reason=digest_check_failed id_prefix={prefix}",
    ) in application
    assert logging.getLogger("aiosqlite").getEffectiveLevel() == logging.INFO
