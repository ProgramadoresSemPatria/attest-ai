"""Certificate storage (ADR 0004, BR-008): stored once per assessment, never changed, read back as untrusted.

Each test runs on SQLite in memory, and again on PostgreSQL when `ATTEST_TEST_POSTGRES_URL` names a local
server: each test then runs in a database of its own, created and dropped by `tests/disposable_postgres.py`;
the database the URL names is never written. Expected digests are the literal ADR vectors from
`test_certificate_hash.py`.
"""

import asyncio
import inspect
import os
import traceback
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn
from uuid import UUID, uuid4

import pytest
from asyncpg.pgproto import pgproto
from sqlalchemy import event, func, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.ports.account_certificates import AccountCertificates
from src.application.ports.certificate_repository import (
    CertificateAlreadyStored,
    CertificateFound,
    CertificateNotFound,
    CertificateRepository,
    CertificateStored,
    StoredCertificateInvalid,
)
from src.domain.entities.certificate import CertificateRecord, StoredCertificate
from src.domain.exceptions.certificate import (
    CertificateHashConflict,
    CertificateStorageError,
    InvalidCertificateRecord,
    RecordRule,
)
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.database.certificate_repository import SqlCertificateRepository, _to_result
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import AccountRow, Base, CertificateRow
from src.presentation.middleware.unhandled_errors import describe_exception
from tests.disposable_postgres import DISPOSABLE_PREFIX, disposable_database
from tests.test_certificate_hash import (
    V1_DIGEST,
    V1_RECORD,
    V1_SALT,
    V2_DIGEST,
    V2_RECORD,
    V2_SALT,
    V3_DIGEST,
    V3_RECORD,
    V3_SALT,
    V4_DIGEST,
    V4_RECORD,
    V4_SALT,
)

pytestmark = pytest.mark.anyio

POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
HASHER = Sha256CertificateHasher()
# Synthetic values whose appearance in an error text or a log line is a leak.
SENTINEL_NAME = "Sentinel Qzx Name"
SENTINEL_EMAIL = "sentinel.qzx@example.invalid"

V1 = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)
V2 = StoredCertificate(record=V2_RECORD, certificate_hash=V2_DIGEST, salt=V2_SALT)
GOLDEN = [
    pytest.param(V1, id="v1-reference"),
    pytest.param(V2, id="v2-accents"),
    pytest.param(
        StoredCertificate(record=V3_RECORD, certificate_hash=V3_DIGEST, salt=V3_SALT), id="v3-escapes"
    ),
    pytest.param(
        StoredCertificate(record=V4_RECORD, certificate_hash=V4_DIGEST, salt=V4_SALT), id="v4-persian"
    ),
]
POSTGRES = pytest.param(
    "postgres", marks=pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")
)


@asynccontextmanager
async def _postgres_engine() -> AsyncIterator[AsyncEngine]:
    """The production engine (asyncpg, hidden parameters) on a database created for this test only."""
    async with disposable_database(POSTGRES_URL) as url:
        created = create_engine(url.render_as_string(hide_password=False))
        try:
            yield created
        finally:
            await created.dispose()


@asynccontextmanager
async def _sqlite_engine(url: str, **options: object) -> AsyncIterator[AsyncEngine]:
    created = create_async_engine(url, hide_parameters=True, **options)
    try:
        yield created
    finally:
        await created.dispose()


async def _with_tables(context: AbstractAsyncContextManager[AsyncEngine]) -> AsyncIterator[AsyncEngine]:
    # No `drop_all`: each database is new (in memory, a new file or a new PostgreSQL database) and goes away
    # with the test.
    async with context as created:
        async with created.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            if created.dialect.name == "postgresql":
                # Certificates here name made-up assessments, as SQLite allows. The foreign key itself is
                # tested on the migrated tables (`test_migrations.py`).
                await conn.execute(
                    text("ALTER TABLE certificates DROP CONSTRAINT fk_certificates_assessment_id")
                )
        yield created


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


def _resealed(record: CertificateRecord) -> StoredCertificate:
    """The same record sealed again: a new salt, so a new hash."""
    sealed = HASHER.seal(record)
    return StoredCertificate(record=record, certificate_hash=sealed.certificate_hash, salt=sealed.salt)


def _values(certificate: StoredCertificate, **changes: object) -> dict[str, object]:
    record = certificate.record
    values: dict[str, object] = {
        "certificate_hash": certificate.certificate_hash,
        "assessment_id": record.assessment_id,
        "format": record.format,
        "candidate_name": record.candidate_name,
        "track": record.track.value,
        "technical_score": record.technical_score,
        "reasoning_score": record.reasoning_score,
        "independence_score": record.independence_score,
        "issued_at": record.issued_at,
        "salt": certificate.salt,
    }
    return {**values, **changes}


def _row(certificate: StoredCertificate, **changes: object) -> CertificateRow:
    return CertificateRow(**_values(certificate, **changes))


async def _insert_raw(sessions: async_sessionmaker[AsyncSession], row: CertificateRow) -> None:
    """Write straight to the table, past the repository: how corrupted or tampered data gets there."""
    async with sessions.begin() as session:
        session.add(row)


async def _execute(sessions: async_sessionmaker[AsyncSession], statement: str) -> None:
    async with sessions.begin() as session:
        await session.execute(text(statement))


async def _count(sessions: async_sessionmaker[AsyncSession]) -> int:
    async with sessions() as session:
        return int(await session.scalar(select(func.count()).select_from(CertificateRow)) or 0)


def _fields(record: CertificateRecord) -> dict[str, object]:
    return {name: getattr(record, name) for name in CertificateRecord.__dataclass_fields__}


def _with_new_assessment(record: CertificateRecord) -> CertificateRecord:
    return CertificateRecord(**{**_fields(record), "assessment_id": uuid4()})


def _formatted(error: BaseException) -> str:
    """Everything Python's own logging would write for this exception, its whole chain included."""
    return "".join(traceback.format_exception(error))


def _assert_no_stored_values(shown: str, certificate: StoredCertificate) -> None:
    for value in (
        certificate.record.candidate_name,
        certificate.certificate_hash,
        certificate.certificate_hash[:13],
        certificate.salt.hex(),
        repr(certificate.salt)[2:20],
        str(certificate.record.assessment_id),
    ):
        assert value not in shown, "a stored value is in the text"


# --- Round trip --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("certificate", GOLDEN)
async def test_golden_vectors_round_trip_unchanged(
    repository: SqlCertificateRepository, certificate: StoredCertificate
) -> None:
    assert await repository.add_once(certificate) == CertificateStored(certificate)
    by_hash = await repository.get_by_hash(certificate.certificate_hash)
    by_assessment = await repository.get_by_assessment(certificate.record.assessment_id)
    assert by_hash == by_assessment == CertificateFound(certificate)
    assert isinstance(by_hash, CertificateFound)
    stored = by_hash.certificate
    assert stored.record == certificate.record
    assert stored.salt == certificate.salt
    assert stored.certificate_hash == certificate.certificate_hash
    # The literal ADR digest still verifies from what came back: no byte of the record or salt changed.
    assert HASHER.matches(stored.record, stored.salt, certificate.certificate_hash) is True


async def test_read_back_values_have_the_exact_domain_types(repository: SqlCertificateRepository) -> None:
    await repository.add_once(V1)
    found = await repository.get_by_hash(V1_DIGEST)
    assert isinstance(found, CertificateFound)
    record = found.certificate.record
    assert type(record.assessment_id) is UUID
    assert type(record.issued_at) is datetime
    assert record.issued_at.tzinfo is not None
    assert record.issued_at.utcoffset() == timedelta(0)
    assert record.issued_at == datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
    assert type(found.certificate.salt) is bytes
    assert all(
        type(score) is int
        for score in (record.technical_score, record.reasoning_score, record.independence_score)
    )


@pytest.mark.parametrize("driver_uuid", ["asyncpg", "subclass"])
def test_driver_uuid_subclass_becomes_an_exact_uuid(driver_uuid: str) -> None:
    # asyncpg returns its own UUID subclass for a native `uuid` column (finding F-1); the record's rules
    # accept only `uuid.UUID` itself. The conversion happens at the storage boundary; the domain stays strict.
    class _SubclassUUID(UUID):
        pass

    raw = str(V1_RECORD.assessment_id)
    value = pgproto.UUID(raw) if driver_uuid == "asyncpg" else _SubclassUUID(raw)
    assert type(value) is not UUID
    result = _to_result(_row(V1, assessment_id=value))
    assert isinstance(result, CertificateFound)
    assert type(result.certificate.record.assessment_id) is UUID
    assert result.certificate.record.assessment_id == V1_RECORD.assessment_id
    assert HASHER.matches(result.certificate.record, result.certificate.salt, V1_DIGEST) is True


def test_sqlite_naive_timestamp_is_restored_as_utc() -> None:
    result = _to_result(_row(V1, issued_at=datetime(2026, 12, 12, 14, 3, 7)))  # noqa: DTZ001 (naive on purpose)
    assert isinstance(result, CertificateFound)
    assert result.certificate.record.issued_at == datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
    assert result.certificate.record.issued_at.tzinfo is UTC


# --- Issued once per assessment ----------------------------------------------------------------------------


async def test_second_add_for_the_assessment_returns_the_stored_certificate_unchanged(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    assert isinstance(await repository.add_once(V1), CertificateStored)
    other_seal = _resealed(V1_RECORD)
    assert other_seal.certificate_hash != V1_DIGEST
    assert await repository.add_once(other_seal) == CertificateAlreadyStored(V1)
    assert await repository.add_once(V1) == CertificateAlreadyStored(V1)
    assert await _count(sessions) == 1
    assert await repository.get_by_hash(other_seal.certificate_hash) == CertificateNotFound()
    assert await repository.get_by_hash(V1_DIGEST) == CertificateFound(V1)


async def test_another_assessment_with_the_same_hash_is_a_conflict_with_no_database_error_chained(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    # A consistent certificate can no longer be written under another assessment's hash through the
    # repository (the hash would not recompute), so the clashing row is written past it.
    await _insert_raw(sessions, _row(V1, assessment_id=uuid4()))
    with pytest.raises(CertificateHashConflict) as caught:
        await repository.add_once(V1)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    _assert_no_stored_values(_formatted(caught.value), V1)
    assert await _count(sessions) == 1
    assert await repository.get_by_assessment(V1_RECORD.assessment_id) == CertificateNotFound()


async def test_hash_conflict_is_not_skipped_by_the_assessment_conflict_target(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    # ON CONFLICT names the assessment only: a clash on the hash (the primary key) still fails the insert.
    await _insert_raw(sessions, _row(V2, certificate_hash=V1_DIGEST))
    with pytest.raises(CertificateHashConflict):
        await repository.add_once(V1)
    assert await _count(sessions) == 1


async def test_assessment_uniqueness_is_enforced_by_the_database(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    await _insert_raw(sessions, _row(V1))
    with pytest.raises(IntegrityError):
        await _insert_raw(sessions, _row(_resealed(V1_RECORD)))
    assert await _count(sessions) == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"salt": V1_SALT[:31]}, id="salt-31-bytes"),
        pytest.param({"salt": V1_SALT + bytes(1)}, id="salt-33-bytes"),
        pytest.param({"technical_score": 101}, id="technical-101"),
        pytest.param({"reasoning_score": -1}, id="reasoning-negative"),
        pytest.param({"independence_score": 101}, id="independence-101"),
        pytest.param({"certificate_hash": V1_DIGEST[:63]}, id="hash-63-chars"),
    ],
)
async def test_database_constraints_refuse_bad_rows(
    sessions: async_sessionmaker[AsyncSession], changes: dict[str, object]
) -> None:
    with pytest.raises(IntegrityError):
        await _insert_raw(sessions, _row(V1, **changes))
    assert await _count(sessions) == 0


# --- Concurrency -------------------------------------------------------------------------------------------


@pytest.fixture(params=["sqlite-file", POSTGRES])
async def shared_engine(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    """An engine whose connections are separate, so concurrent calls really run in separate transactions."""
    if request.param == "sqlite-file":
        context = _sqlite_engine(f"sqlite+aiosqlite:///{tmp_path / 'certificates.db'}")
    else:
        context = _postgres_engine()
    async for created in _with_tables(context):
        yield created


@pytest.fixture
def checkouts(shared_engine: AsyncEngine) -> Iterator[list[int]]:
    """Connections checked out of the pool, as `[now, most at once]`."""
    counts = [0, 0]

    def checked_out(*_: object) -> None:
        counts[0] += 1
        counts[1] = max(counts)

    def checked_in(*_: object) -> None:
        counts[0] -= 1

    pool = shared_engine.sync_engine.pool
    event.listen(pool, "checkout", checked_out)
    event.listen(pool, "checkin", checked_in)
    yield counts
    event.remove(pool, "checkout", checked_out)
    event.remove(pool, "checkin", checked_in)


async def test_concurrent_adds_for_one_assessment_store_one_certificate(
    shared_engine: AsyncEngine, checkouts: list[int]
) -> None:
    sessions = create_session_factory(shared_engine)
    repository = SqlCertificateRepository(sessions, HASHER)
    attempts = [_resealed(V1_RECORD) for _ in range(8)]
    results = await asyncio.gather(*(repository.add_once(attempt) for attempt in attempts))

    # More than one connection at once: the attempts ran in overlapping transactions, not one by one.
    assert checkouts[1] > 1
    stored = [result for result in results if isinstance(result, CertificateStored)]
    already = [result for result in results if isinstance(result, CertificateAlreadyStored)]
    assert len(stored) == 1
    assert len(already) == len(attempts) - 1
    winner = stored[0].certificate
    assert all(result.certificate == winner for result in already)
    assert await _count(sessions) == 1
    assert await repository.get_by_assessment(V1_RECORD.assessment_id) == CertificateFound(winner)


async def _wait_until_blocked(engine: AsyncEngine, tasks: list[asyncio.Task[object]]) -> None:
    """Return once every attempt waits on the winner's open transaction; fail if one finishes first.

    PostgreSQL: each attempt shows in `pg_stat_activity` waiting on a lock. SQLite reports no such thing:
    there, none may finish within the window while the winner holds the write lock.
    """
    for _ in range(100):
        assert not any(task.done() for task in tasks), "an attempt finished before the winner committed"
        if engine.dialect.name == "postgresql":
            async with engine.connect() as conn:
                waiting = await conn.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                    )
                )
            if waiting == len(tasks):
                return
        elif _ >= 10:
            return
        await asyncio.sleep(0.05)
    pytest.fail("the attempts never all waited on the winner's lock")


@pytest.mark.parametrize("attempts", ["identical", "other-salts", "mixed"])
async def test_concurrent_adds_wait_for_the_uncommitted_winner_and_return_it(
    shared_engine: AsyncEngine, attempts: str
) -> None:
    sessions = create_session_factory(shared_engine)
    repository = SqlCertificateRepository(sessions, HASHER)
    winner = _resealed(V1_RECORD)
    others = [_resealed(V1_RECORD) for _ in range(4)]
    tried = {"identical": [winner] * 4, "other-salts": others, "mixed": [winner, *others[:2], winner]}[
        attempts
    ]
    async with shared_engine.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(insert(CertificateRow).values(_values(winner)))
        tasks = [asyncio.create_task(repository.add_once(attempt)) for attempt in tried]
        await _wait_until_blocked(shared_engine, tasks)
        await transaction.commit()
    results = await asyncio.gather(*tasks)
    # Each attempt, the very certificate the winner wrote included, gets the winner's stored certificate.
    assert results == [CertificateAlreadyStored(winner)] * len(tried)
    assert await _count(sessions) == 1
    assert await repository.get_by_assessment(V1_RECORD.assessment_id) == CertificateFound(winner)


async def test_concurrent_identical_adds_store_once_and_all_return_it(shared_engine: AsyncEngine) -> None:
    sessions = create_session_factory(shared_engine)
    repository = SqlCertificateRepository(sessions, HASHER)
    results = await asyncio.gather(*(repository.add_once(V1) for _ in range(8)))
    assert results.count(CertificateStored(V1)) == 1
    assert results.count(CertificateAlreadyStored(V1)) == 7
    assert await repository.get_by_hash(V1_DIGEST) == CertificateFound(V1)


async def test_concurrent_hash_clash_with_another_assessment_is_a_conflict(
    shared_engine: AsyncEngine,
) -> None:
    sessions = create_session_factory(shared_engine)
    repository = SqlCertificateRepository(sessions, HASHER)
    clashing = _values(V1, assessment_id=uuid4())  # written past the repository: its hash cannot recompute
    async with shared_engine.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(insert(CertificateRow).values(clashing))
        tasks = [asyncio.create_task(repository.add_once(V1))]
        await _wait_until_blocked(shared_engine, tasks)
        await transaction.commit()
    with pytest.raises(CertificateHashConflict):
        await tasks[0]
    assert await _count(sessions) == 1
    assert await repository.get_by_assessment(V1_RECORD.assessment_id) == CertificateNotFound()
    async with sessions() as session:
        stored = await session.scalar(select(CertificateRow.assessment_id))
    assert stored == clashing["assessment_id"]  # the existing row is not overwritten


# --- Refused before any query ------------------------------------------------------------------------------


class _NoDatabase:
    """A session factory that fails the test if the repository opens a session."""

    def __call__(self) -> NoReturn:
        raise AssertionError("no database access expected")

    def begin(self) -> NoReturn:
        raise AssertionError("no database access expected")


def _offline() -> SqlCertificateRepository:
    return SqlCertificateRepository(_NoDatabase(), HASHER)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "certificate_hash",
    [
        pytest.param(V1_DIGEST.upper(), id="uppercase"),
        pytest.param(V1_DIGEST[:63], id="63-chars"),
        pytest.param(V1_DIGEST + "0", id="65-chars"),
        pytest.param(V1_DIGEST + chr(10), id="trailing-newline"),
        pytest.param("' OR 1=1 --" + "0" * 53, id="sql-like"),
        pytest.param(V1_DIGEST.encode(), id="bytes"),
        pytest.param(None, id="none"),
    ],
)
async def test_malformed_identifier_is_not_found_without_a_query(certificate_hash: object) -> None:
    assert await _offline().get_by_hash(certificate_hash) == CertificateNotFound()


def _invalid_writes() -> list[object]:
    bad_score = CertificateRecord(**{**_fields(V1_RECORD), "technical_score": 101})
    return [
        pytest.param(
            StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT[:31]),
            "salt",
            RecordRule.LENGTH,
            id="salt-31-bytes",
        ),
        pytest.param(
            StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=bytearray(V1_SALT)),  # type: ignore[arg-type]
            "salt",
            RecordRule.TYPE,
            id="salt-bytearray",
        ),
        pytest.param(
            StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST.upper(), salt=V1_SALT),
            "certificate_hash",
            RecordRule.PATTERN,
            id="hash-uppercase",
        ),
        pytest.param(
            StoredCertificate(record=bad_score, certificate_hash=V1_DIGEST, salt=V1_SALT),
            "technical_score",
            RecordRule.RANGE,
            id="score-101",
        ),
        pytest.param(V1_RECORD, "certificate", RecordRule.TYPE, id="record-not-certificate"),
    ]


# Structurally valid, cryptographically inconsistent (finding M1): each would leave its assessment with an
# invalid certificate for good, since one certificate per assessment is never replaced.
INCONSISTENT = [
    pytest.param(
        StoredCertificate(record=V1_RECORD, certificate_hash="0" * 64, salt=V1_SALT),
        id="well-formed-wrong-hash",
    ),
    pytest.param(
        StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V2_SALT),
        id="digest-other-salt",
    ),
    pytest.param(
        StoredCertificate(record=V1_RECORD, certificate_hash=V2_DIGEST, salt=V2_SALT),
        id="other-vector-digest",
    ),
    pytest.param(
        StoredCertificate(record=_with_new_assessment(V1_RECORD), certificate_hash=V1_DIGEST, salt=V1_SALT),
        id="seal-reused-for-another-assessment",
    ),
]


@pytest.mark.parametrize(("certificate", "field", "rule"), _invalid_writes())
async def test_invalid_certificate_is_refused_before_any_query(
    certificate: object, field: str, rule: RecordRule
) -> None:
    with pytest.raises(InvalidCertificateRecord) as caught:
        await _offline().add_once(certificate)
    assert (caught.value.field, caught.value.rule) == (field, rule)


@pytest.mark.parametrize("certificate", INCONSISTENT)
async def test_inconsistent_certificate_is_refused_before_any_query(certificate: StoredCertificate) -> None:
    with pytest.raises(InvalidCertificateRecord) as caught:
        await _offline().add_once(certificate)
    assert (caught.value.field, caught.value.rule) == ("certificate_hash", RecordRule.MISMATCH)
    _assert_no_stored_values(_formatted(caught.value), certificate)


@pytest.mark.parametrize("certificate", INCONSISTENT)
async def test_inconsistent_certificate_does_not_take_the_assessment(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    certificate: StoredCertificate,
) -> None:
    with pytest.raises(InvalidCertificateRecord):
        await repository.add_once(certificate)
    assert await _count(sessions) == 0
    # The assessment can still get its consistent certificate.
    consistent = _resealed(certificate.record)
    assert await repository.add_once(consistent) == CertificateStored(consistent)


async def test_get_by_assessment_refuses_a_non_uuid() -> None:
    with pytest.raises(TypeError):
        await _offline().get_by_assessment(str(V1_RECORD.assessment_id))  # type: ignore[arg-type]


async def test_missing_certificate_is_not_found(repository: SqlCertificateRepository) -> None:
    assert await repository.get_by_hash("0" * 64) == CertificateNotFound()
    assert await repository.get_by_assessment(uuid4()) == CertificateNotFound()


# --- Corrupted stored data ---------------------------------------------------------------------------------

CORRUPTIONS = [
    pytest.param({"track": "bogus_engineer"}, "track", RecordRule.UNSUPPORTED, id="unknown-track"),
    pytest.param({"track": "DATA_ENGINEER"}, "track", RecordRule.UNSUPPORTED, id="track-member-name"),
    pytest.param(
        {"format": "attest.ai/certificate/v2"}, "format", RecordRule.UNSUPPORTED, id="unknown-format"
    ),
    pytest.param(
        {"candidate_name": "Jose" + chr(0x301)}, "candidate_name", RecordRule.NORMALIZATION, id="nfd"
    ),
    pytest.param(
        {"candidate_name": "Maria" + chr(10) + "Silva"},
        "candidate_name",
        RecordRule.CONTROL_CHARACTER,
        id="control-character",
    ),
    pytest.param({"candidate_name": ""}, "candidate_name", RecordRule.LENGTH, id="empty-name"),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7, 5, tzinfo=UTC)},
        "issued_at",
        RecordRule.PRECISION,
        id="microseconds",
    ),
    pytest.param(
        {"assessment_id": UUID("0193b3a2-6f1e-7c4a-9b8d-2f5e1a7c3d90")},
        "assessment_id",
        RecordRule.UUID_VERSION,
        id="uuid-v7",
    ),
    pytest.param(
        {"certificate_hash": V1_DIGEST.upper()}, "certificate_hash", RecordRule.PATTERN, id="uppercase-hash"
    ),
]


@pytest.mark.parametrize(("changes", "field", "rule"), CORRUPTIONS)
async def test_corrupted_row_is_an_invalid_result_never_a_certificate(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    changes: dict[str, object],
    field: str,
    rule: RecordRule,
) -> None:
    row = _row(V1, **changes)
    await _insert_raw(sessions, row)
    expected = StoredCertificateInvalid(field, rule)
    assert await repository.get_by_assessment(row.assessment_id) == expected
    if row.certificate_hash == V1_DIGEST:
        assert await repository.get_by_hash(V1_DIGEST) == expected
    # Issuing again for that assessment reports the bad stored data instead of a certificate.
    if row.assessment_id == V1_RECORD.assessment_id:
        assert await repository.add_once(V1) == expected
        assert await _count(sessions) == 1


@pytest.mark.parametrize(
    ("value", "field"),
    [
        pytest.param(7, "track", id="track-int"),
        pytest.param(b"data_engineer", "track", id="track-bytes"),
        pytest.param(87.5, "technical_score", id="score-float"),
        pytest.param(True, "reasoning_score", id="score-bool"),
        pytest.param("2026-12-12T14:03:07Z", "issued_at", id="timestamp-text"),
        pytest.param(bytearray(V1_SALT), "salt", id="salt-bytearray"),
    ],
)
def test_stored_value_of_another_type_is_a_type_violation(value: object, field: str) -> None:
    assert _to_result(_row(V1, **{field: value})) == StoredCertificateInvalid(field, RecordRule.TYPE)


async def test_sqlite_value_of_the_wrong_type_is_an_invalid_result(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    if engine.dialect.name != "sqlite":
        pytest.skip("SQLite keeps a REAL in an INTEGER column; PostgreSQL refuses it on write")
    await _insert_raw(sessions, _row(V1))
    await _execute(sessions, "UPDATE certificates SET technical_score = 87.5")
    assert await repository.get_by_hash(V1_DIGEST) == StoredCertificateInvalid(
        "technical_score", RecordRule.TYPE
    )


# Values the driver cannot decode into the column's Python type (finding L1). SQLite stores anything in any
# column, and its decoders then raise with the value in the message. PostgreSQL stores a year past 9999,
# which asyncpg cannot turn into a `datetime`.
UNDECODABLE = [
    pytest.param(
        "sqlite",
        "issued_at = 'garbage " + SENTINEL_NAME + "'",
        "issued_at",
        id="sqlite-timestamp-text",
    ),
    pytest.param("sqlite", "issued_at = 12345", "issued_at", id="sqlite-timestamp-int"),
    pytest.param("sqlite", "assessment_id = 'not-a-uuid'", "assessment_id", id="sqlite-uuid-text"),
    pytest.param(
        "postgresql", "issued_at = '10000-01-01 00:00:00+00'", "issued_at", id="postgres-year-10000"
    ),
]


@pytest.mark.parametrize(("dialect", "assignment", "field"), UNDECODABLE)
async def test_undecodable_stored_value_is_an_invalid_result(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],
    engine: AsyncEngine,
    dialect: str,
    assignment: str,
    field: str,
) -> None:
    if engine.dialect.name != dialect:
        pytest.skip(f"a {dialect} corruption")
    await repository.add_once(V1)
    await _execute(sessions, f"UPDATE certificates SET {assignment}")  # noqa: S608 (the test's own literals)
    expected = StoredCertificateInvalid(field, RecordRule.TYPE)
    assert await repository.get_by_hash(V1_DIGEST) == expected
    if field != "assessment_id":
        assert await repository.get_by_assessment(V1_RECORD.assessment_id) == expected
        assert await repository.add_once(_resealed(V1_RECORD)) == expected
    assert await _count(sessions) == 1
    # Still usable afterwards: the failed fetches left no broken connection or transaction behind.
    assert await repository.add_once(V2) == CertificateStored(V2)


async def test_postgres_infinite_timestamp_is_an_invalid_result(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL's 'infinity' timestamp")
    await repository.add_once(V1)
    await _execute(sessions, "UPDATE certificates SET issued_at = 'infinity'")
    found = await repository.get_by_hash(V1_DIGEST)
    assert isinstance(found, StoredCertificateInvalid)
    assert found.field == "issued_at"


# --- Failures: never a success, nothing half-written, no stored value in the error ------------------------


@asynccontextmanager
async def _refuse_every_insert(
    sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> AsyncIterator[None]:
    """A trigger refusing every insert: a constraint the repository does not know about."""
    if engine.dialect.name == "sqlite":
        await _execute(
            sessions,
            "CREATE TRIGGER refuse_all BEFORE INSERT ON certificates "
            "BEGIN SELECT RAISE(ABORT, 'refused by test'); END",
        )
        try:
            yield
        finally:
            await _execute(sessions, "DROP TRIGGER refuse_all")
        return
    await _execute(
        sessions,
        "CREATE FUNCTION refuse_all() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'refused by test' USING ERRCODE = 'check_violation', "
        "CONSTRAINT = 'ck_refused_by_test'; END $$",
    )
    await _execute(
        sessions,
        "CREATE TRIGGER refuse_all BEFORE INSERT ON certificates FOR EACH ROW EXECUTE FUNCTION refuse_all()",
    )
    try:
        yield
    finally:
        await _execute(sessions, "DROP TRIGGER refuse_all ON certificates")
        await _execute(sessions, "DROP FUNCTION refuse_all()")


async def test_unexpected_integrity_error_is_a_storage_error_and_rolls_back(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    async with _refuse_every_insert(sessions, engine):
        with pytest.raises(CertificateStorageError) as caught:
            await repository.add_once(V1)
        assert await _count(sessions) == 0
    error = caught.value
    assert error.reason == "integrity"
    assert error.__cause__ is None
    assert error.__context__ is None
    _assert_no_stored_values(_formatted(error), V1)
    if engine.dialect.name == "postgresql":
        assert (error.sqlstate, error.constraint) == ("23514", "ck_refused_by_test")
    else:
        assert error.sqlstate == "SQLITE_CONSTRAINT_TRIGGER"
    assert await repository.add_once(V1) == CertificateStored(V1)


async def test_unexpected_integrity_error_is_never_already_stored(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    # Finding L2: the assessment has a certificate, and a new insert fails for an unrelated reason. Before
    # the targeted ON CONFLICT, that failure was reported as the existing certificate.
    await repository.add_once(V1)
    async with _refuse_every_insert(sessions, engine):
        with pytest.raises(CertificateStorageError):
            await repository.add_once(_resealed(V1_RECORD))
        # Even the identical certificate: a refused write is never reported as a success.
        with pytest.raises(CertificateStorageError):
            await repository.add_once(V1)
    assert await repository.add_once(V1) == CertificateAlreadyStored(V1)
    assert await _count(sessions) == 1


async def test_postgres_driver_detail_reaches_the_error_chain_but_not_the_log(
    sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    # Finding H2. `hide_parameters` keeps bound values out of SQLAlchemy's text, but PostgreSQL's DETAIL,
    # in the driver error chained under it, quotes the row. The crash log never writes that message.
    if engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL's DETAIL")
    named = StoredCertificate(
        record=CertificateRecord(**{**_fields(V1_RECORD), "candidate_name": SENTINEL_NAME}),
        certificate_hash=V1_DIGEST,
        salt=V1_SALT,
    )
    with pytest.raises(IntegrityError) as check_violation:
        await _insert_raw(sessions, _row(named, technical_score=101))
    assert SENTINEL_NAME in _formatted(check_violation.value)  # the leak is real
    logged = describe_exception(check_violation.value)
    _assert_no_stored_values(logged, named)
    assert "sqlstate=23514" in logged
    assert "constraint_name=ck_certificates_technical_score" in logged

    await _insert_raw(sessions, _row(V1))
    with pytest.raises(IntegrityError) as duplicate_hash:
        await _insert_raw(sessions, _row(V1, assessment_id=uuid4()))
    assert V1_DIGEST in _formatted(duplicate_hash.value)
    assert V1_DIGEST[:13] not in describe_exception(duplicate_hash.value)

    account = {
        "email": SENTINEL_EMAIL,
        "password_hash": "x",
        "email_verified_at": None,
        "created_at": datetime(2026, 12, 9, tzinfo=UTC),
        "password_changed_at": None,
    }
    async with sessions.begin() as session:
        session.add(AccountRow(id=uuid4(), **account))
    with pytest.raises(IntegrityError) as duplicate_email:
        async with sessions.begin() as session:
            session.add(AccountRow(id=uuid4(), **account))
    assert SENTINEL_EMAIL in _formatted(duplicate_email.value)
    logged = describe_exception(duplicate_email.value)
    assert SENTINEL_EMAIL not in logged
    assert "constraint_name=uq_accounts_email" in logged


async def test_postgres_driver_returns_a_uuid_subclass_that_is_normalized(
    repository: SqlCertificateRepository, sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("the driver behaviour behind finding F-1 is asyncpg's")
    await repository.add_once(V1)
    async with sessions() as session:
        raw = await session.scalar(select(CertificateRow.assessment_id))
    assert type(raw) is not UUID  # what the database hands back
    found = await repository.get_by_hash(V1_DIGEST)
    assert isinstance(found, CertificateFound)
    assert type(found.certificate.record.assessment_id) is UUID  # what the domain receives


async def test_postgres_name_length_counts_code_points(
    sessions: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("SQLite does not enforce varchar lengths")
    two_byte = chr(0xE7)  # 2 bytes in UTF-8
    await _insert_raw(sessions, _row(V1, candidate_name=two_byte * 120))  # 240 bytes, 120 code points
    with pytest.raises(DBAPIError):
        await _insert_raw(
            sessions, _row(_resealed(_with_new_assessment(V1_RECORD)), candidate_name="a" * 121)
        )
    assert await _count(sessions) == 1


async def test_postgres_tests_run_in_a_database_of_their_own(engine: AsyncEngine) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("the disposable database is PostgreSQL's")
    async with engine.connect() as conn:
        current = await conn.scalar(text("SELECT current_database()"))
    assert str(current).startswith(DISPOSABLE_PREFIX)
    assert current != make_url(POSTGRES_URL).database


def test_production_engine_hides_sql_parameters() -> None:
    engine = create_engine("postgresql+asyncpg://user:password@127.0.0.1:9/never_connected")
    assert engine.sync_engine.hide_parameters is True


# --- Contract and diagnostics ------------------------------------------------------------------------------


def _public(cls: type) -> set[str]:
    return {name for name in vars(cls) if not name.startswith("_")}


def test_repository_has_no_update_operation() -> None:
    expected = {"add_once", "get_by_hash", "get_by_assessment"}
    assert _public(CertificateRepository) == expected
    # Plus the account's list (`AccountCertificates`), a read: still no update or delete.
    assert _public(SqlCertificateRepository) == expected | {"owned_page"}
    assert _public(AccountCertificates) == {"owned_page"}
    assert inspect.signature(SqlCertificateRepository.owned_page) == inspect.signature(
        AccountCertificates.owned_page
    )


@pytest.mark.parametrize("name", ["add_once", "get_by_hash", "get_by_assessment"])
def test_adapter_signatures_match_the_port(name: str) -> None:
    # Checked here at run time: the gate's mypy reads `src` only, so a typed assignment in this file would
    # prove nothing there.
    assert inspect.signature(getattr(SqlCertificateRepository, name)) == inspect.signature(
        getattr(CertificateRepository, name)
    )
    assert inspect.iscoroutinefunction(getattr(SqlCertificateRepository, name))


def test_reprs_show_no_hash_salt_or_candidate_data() -> None:
    texts = [
        repr(V1),
        repr(CertificateStored(V1)),
        repr(CertificateAlreadyStored(V1)),
        repr(CertificateFound(V1)),
        repr(StoredCertificateInvalid("candidate_name", RecordRule.NORMALIZATION)),
        repr(_row(V1)),
    ]
    for value in ("Maria", V1_DIGEST[:12], V1_SALT.hex()[:16], "3f1c9e2a", "data_engineer"):
        assert all(value not in shown for shown in texts), value
