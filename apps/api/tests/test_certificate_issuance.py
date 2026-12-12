"""The certificate part of issuing (ADR 0004, BR-008): stored once, returned unchanged, never sealed twice.

Runs on the real repository and hasher, on SQLite and on a disposable PostgreSQL when
`ATTEST_TEST_POSTGRES_URL` is set (the fixtures of `test_certificate_repository.py`). Scripted fakes stand in
only for the failures a real database or hasher cannot be made to produce on demand.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.application.ports.certificate import SealedCertificate
from src.application.ports.certificate_repository import (
    AddResult,
    CertificateAlreadyStored,
    CertificateFound,
    CertificateNotFound,
    LookupResult,
)
from src.application.services.certificate_issuance import (
    CertificateExisting,
    CertificateIssuance,
    CertificateIssued,
    CertificateNotIssuable,
    CertificateRecordRefused,
    IssuanceFacts,
    StoredCertificateUnusable,
)
from src.domain.entities.certificate import CertificateRecord, StoredCertificate
from src.domain.exceptions.certificate import (
    CertificateHashConflict,
    CertificateStorageError,
    RecordRule,
)
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import CertificateRow
from tests.test_certificate_hash import V1_DIGEST, V1_RECORD, V1_SALT
from tests.test_certificate_repository import (  # noqa: F401 (pytest fixtures, used by name)
    HASHER,
    _count,
    _insert_raw,
    _row,
    _values,
    _wait_until_blocked,
    engine,
    sessions,
    shared_engine,
)

pytestmark = pytest.mark.anyio

ISSUE_TIME = datetime(2026, 12, 12, 14, 3, 7, 999_999, tzinfo=UTC)
V1_FACTS = IssuanceFacts(
    candidate_name=V1_RECORD.candidate_name,
    track=V1_RECORD.track,
    technical_score=V1_RECORD.technical_score,
    reasoning_score=V1_RECORD.reasoning_score,
    independence_score=V1_RECORD.independence_score,
)
V1 = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)


def _clock(value: datetime = ISSUE_TIME) -> Callable[[], datetime]:
    return lambda: value


class _Loader:
    """The caller's facts: counts calls, so a test can prove they were not even asked for."""

    def __init__(self, facts: IssuanceFacts | None = V1_FACTS, error: Exception | None = None) -> None:
        self.facts = facts
        self.error = error
        self.calls = 0

    async def __call__(self) -> IssuanceFacts | None:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.facts


def _facts(**changes: object) -> IssuanceFacts:
    fields = {name: getattr(V1_FACTS, name) for name in IssuanceFacts.__dataclass_fields__}
    return IssuanceFacts(**{**fields, **changes})


@pytest.fixture
def repository(sessions: async_sessionmaker[AsyncSession]) -> SqlCertificateRepository:  # noqa: F811
    return SqlCertificateRepository(sessions, HASHER)


@pytest.fixture
def issuance(repository: SqlCertificateRepository) -> CertificateIssuance:
    return CertificateIssuance(repository, HASHER, _clock())


# --- Issuing a new certificate -----------------------------------------------------------------------------


async def test_new_certificate_is_sealed_from_the_facts_and_stored_once(
    issuance: CertificateIssuance,
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    loader = _Loader()
    result = await issuance.issue(V1_RECORD.assessment_id, loader)
    assert isinstance(result, CertificateIssued)
    certificate = result.certificate
    # The facts become exactly the ADR 0004 reference record: same canonical bytes, a fresh salt.
    assert certificate.record == V1_RECORD
    assert certificate.salt != V1_SALT
    assert HASHER.matches(certificate.record, certificate.salt, certificate.certificate_hash) is True
    assert loader.calls == 1
    assert await _count(sessions) == 1
    assert await repository.get_by_assessment(V1_RECORD.assessment_id) == CertificateFound(certificate)


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(ISSUE_TIME, id="utc-microseconds"),
        pytest.param(datetime(2026, 12, 12, 17, 3, 7, 1, tzinfo=timezone(timedelta(hours=3))), id="utc+3"),
        pytest.param(
            datetime(2026, 12, 12, 11, 3, 7, 500_000, tzinfo=timezone(timedelta(hours=-3))), id="utc-3"
        ),
    ],
)
async def test_issue_time_is_utc_truncated_to_whole_seconds(
    repository: SqlCertificateRepository, now: datetime
) -> None:
    result = await CertificateIssuance(repository, HASHER, _clock(now)).issue(
        V1_RECORD.assessment_id, _Loader()
    )
    assert isinstance(result, CertificateIssued)
    issued_at = result.certificate.record.issued_at
    assert issued_at == datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
    assert issued_at.tzinfo is UTC
    assert issued_at.microsecond == 0


async def test_naive_clock_is_refused_and_nothing_is_stored(
    repository: SqlCertificateRepository,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    issuance = CertificateIssuance(repository, HASHER, _clock(datetime(2026, 12, 12, 14, 3, 7)))  # noqa: DTZ001 (naive on purpose)
    result = await issuance.issue(V1_RECORD.assessment_id, _Loader())
    assert result == CertificateRecordRefused("issued_at", RecordRule.TIMEZONE)
    assert await _count(sessions) == 0


# --- Eligibility and the facts -----------------------------------------------------------------------------


async def test_ineligible_assessment_issues_nothing(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    assert await issuance.issue(V1_RECORD.assessment_id, _Loader(facts=None)) == CertificateNotIssuable()
    assert await _count(sessions) == 0


async def test_an_error_loading_the_facts_propagates_and_issues_nothing(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    with pytest.raises(LookupError):
        await issuance.issue(V1_RECORD.assessment_id, _Loader(error=LookupError("assessment store down")))
    assert await _count(sessions) == 0


@pytest.mark.parametrize(
    ("changes", "field", "rule"),
    [
        pytest.param({"technical_score": 101}, "technical_score", RecordRule.RANGE, id="score-101"),
        pytest.param({"reasoning_score": -1}, "reasoning_score", RecordRule.RANGE, id="score-negative"),
        pytest.param({"independence_score": True}, "independence_score", RecordRule.TYPE, id="score-bool"),
        pytest.param({"technical_score": 87.5}, "technical_score", RecordRule.TYPE, id="score-float"),
        pytest.param({"track": "data_engineer"}, "track", RecordRule.TYPE, id="track-text"),
        pytest.param({"candidate_name": ""}, "candidate_name", RecordRule.LENGTH, id="name-empty"),
        pytest.param(
            {"candidate_name": "Maria" + chr(0x200B) + "Silva"},
            "candidate_name",
            RecordRule.CHARACTER,
            id="name-issue-only-rule",
        ),
    ],
)
async def test_facts_that_break_a_record_rule_are_refused_and_nothing_is_stored(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    changes: dict[str, object],
    field: str,
    rule: RecordRule,
) -> None:
    # The scores are taken as given and checked, never computed or corrected here.
    result = await issuance.issue(V1_RECORD.assessment_id, _Loader(_facts(**changes)))
    assert result == CertificateRecordRefused(field, rule)
    assert await _count(sessions) == 0


async def test_facts_of_another_type_are_a_programming_error(issuance: CertificateIssuance) -> None:
    async def wrong() -> object:
        return V1_RECORD

    with pytest.raises(TypeError):
        await issuance.issue(V1_RECORD.assessment_id, wrong)


# --- An existing certificate -------------------------------------------------------------------------------


async def test_existing_certificate_is_returned_unchanged_without_asking_for_facts(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    first = await issuance.issue(V1_RECORD.assessment_id, _Loader())
    assert isinstance(first, CertificateIssued)
    # The account's name changed since: the certificate keeps the name copied at issue.
    renamed = _Loader(_facts(candidate_name="Maria Souza", technical_score=99))
    again = await issuance.issue(V1_RECORD.assessment_id, renamed)
    assert again == CertificateExisting(first.certificate)
    assert renamed.calls == 0
    assert await _count(sessions) == 1


async def test_existing_reference_certificate_is_verified_and_returned(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
) -> None:
    await _insert_raw(sessions, _row(V1))  # the literal ADR 0004 vector, stored before
    loader = _Loader()
    assert await issuance.issue(V1_RECORD.assessment_id, loader) == CertificateExisting(V1)
    assert loader.calls == 0


@pytest.mark.parametrize(
    ("changes", "field", "rule"),
    [
        pytest.param({"technical_score": 99}, "certificate_hash", RecordRule.MISMATCH, id="tampered-score"),
        pytest.param(
            {"candidate_name": "Mallory"}, "certificate_hash", RecordRule.MISMATCH, id="tampered-name"
        ),
        pytest.param({"salt": bytes(32)}, "certificate_hash", RecordRule.MISMATCH, id="replaced-salt"),
        pytest.param({"track": "bogus_engineer"}, "track", RecordRule.UNSUPPORTED, id="invalid-track"),
        pytest.param(
            {"certificate_hash": V1_DIGEST.upper()}, "certificate_hash", RecordRule.PATTERN, id="bad-id"
        ),
    ],
)
async def test_corrupted_existing_certificate_fails_closed_and_is_never_replaced(
    issuance: CertificateIssuance,
    sessions: async_sessionmaker[AsyncSession],  # noqa: F811
    caplog: pytest.LogCaptureFixture,
    changes: dict[str, object],
    field: str,
    rule: RecordRule,
) -> None:
    await _insert_raw(sessions, _row(V1, **changes))
    loader = _Loader()
    assert await issuance.issue(V1_RECORD.assessment_id, loader) == StoredCertificateUnusable(field, rule)
    assert loader.calls == 0  # nothing new is sealed
    assert await _count(sessions) == 1
    logged = caplog.text
    assert "reason=stored_certificate_unusable" in logged
    for value in ("Maria", "Mallory", V1_DIGEST[:13], V1_SALT.hex()[:16], str(V1_RECORD.assessment_id)):
        assert value not in logged


# --- Concurrent issue --------------------------------------------------------------------------------------


async def test_concurrent_issues_store_one_certificate_and_all_return_it(
    shared_engine: AsyncEngine,  # noqa: F811
) -> None:
    shared_sessions = create_session_factory(shared_engine)
    issuance = CertificateIssuance(SqlCertificateRepository(shared_sessions, HASHER), HASHER, _clock())
    results = await asyncio.gather(*(issuance.issue(V1_RECORD.assessment_id, _Loader()) for _ in range(8)))
    issued = [result for result in results if isinstance(result, CertificateIssued)]
    existing = [result for result in results if isinstance(result, CertificateExisting)]
    assert len(issued) == 1
    assert len(existing) == 7
    assert all(result.certificate == issued[0].certificate for result in existing)
    assert await _count(shared_sessions) == 1


async def test_issue_waits_for_an_uncommitted_winner_and_returns_it_verified(
    shared_engine: AsyncEngine,  # noqa: F811
) -> None:
    shared_sessions = create_session_factory(shared_engine)
    issuance = CertificateIssuance(SqlCertificateRepository(shared_sessions, HASHER), HASHER, _clock())
    async with shared_engine.connect() as holder:
        transaction = await holder.begin()
        await holder.execute(insert(CertificateRow).values(_values(V1)))
        tasks = [asyncio.create_task(issuance.issue(V1_RECORD.assessment_id, _Loader())) for _ in range(3)]
        await _wait_until_blocked(shared_engine, tasks)
        await transaction.commit()
    assert await asyncio.gather(*tasks) == [CertificateExisting(V1)] * 3
    assert await _count(shared_sessions) == 1


# --- Repository and hasher failures (scripted) -------------------------------------------------------------


NOT_FOUND = CertificateNotFound()


class _ScriptedRepository:
    def __init__(
        self,
        lookup: LookupResult | Exception = NOT_FOUND,
        add: AddResult | Exception | None = None,
    ) -> None:
        self.lookup = lookup
        self.add = add
        self.added: list[StoredCertificate] = []

    async def add_once(self, certificate: StoredCertificate) -> AddResult:
        self.added.append(certificate)
        if isinstance(self.add, Exception):
            raise self.add
        assert self.add is not None
        return self.add

    async def get_by_hash(self, certificate_hash: str) -> LookupResult:
        raise AssertionError("issuing never looks a certificate up by its identifier")

    async def get_by_assessment(self, assessment_id: UUID) -> LookupResult:
        if isinstance(self.lookup, Exception):
            raise self.lookup
        return self.lookup


def _tampered(certificate: StoredCertificate, **changes: object) -> StoredCertificate:
    fields = {name: getattr(certificate.record, name) for name in CertificateRecord.__dataclass_fields__}
    return StoredCertificate(
        record=CertificateRecord(**{**fields, **changes}),
        certificate_hash=certificate.certificate_hash,
        salt=certificate.salt,
    )


@pytest.mark.parametrize(
    ("winner", "field"),
    [
        pytest.param(_tampered(V1, technical_score=1), "certificate_hash", id="winner-does-not-recompute"),
        pytest.param(
            _tampered(V1, assessment_id=uuid4()), "assessment_id", id="winner-of-another-assessment"
        ),
    ],
)
async def test_concurrent_winner_is_returned_only_if_it_verifies(
    winner: StoredCertificate, field: str
) -> None:
    repository = _ScriptedRepository(add=CertificateAlreadyStored(winner))
    result = await CertificateIssuance(repository, HASHER, _clock()).issue(V1_RECORD.assessment_id, _Loader())
    assert result == StoredCertificateUnusable(field, RecordRule.MISMATCH)
    assert len(repository.added) == 1


@pytest.mark.parametrize(
    "error", [CertificateHashConflict(), CertificateStorageError("integrity", sqlstate="23514")]
)
async def test_storage_refusals_propagate_and_nothing_is_issued(error: Exception) -> None:
    repository = _ScriptedRepository(add=error)
    with pytest.raises(type(error)):
        await CertificateIssuance(repository, HASHER, _clock()).issue(V1_RECORD.assessment_id, _Loader())


async def test_a_failing_lookup_propagates_before_any_fact_is_asked_for() -> None:
    loader = _Loader()
    repository = _ScriptedRepository(lookup=ConnectionError("database down"))
    with pytest.raises(ConnectionError):
        await CertificateIssuance(repository, HASHER, _clock()).issue(V1_RECORD.assessment_id, loader)
    assert loader.calls == 0
    assert repository.added == []


class _FailingHasher:
    """A hasher whose sealing fails with something other than a record rule, or whose check says no."""

    def __init__(self, seal_error: Exception | None = None, matches: bool = True) -> None:
        self.seal_error = seal_error
        self.match = matches

    def seal(self, record: CertificateRecord) -> SealedCertificate:
        if self.seal_error is not None:
            raise self.seal_error
        return HASHER.seal(record)

    def matches(self, record: CertificateRecord, salt: bytes, certificate_hash: str) -> bool:
        return self.match


async def test_a_sealing_failure_propagates_and_nothing_is_stored() -> None:
    repository = _ScriptedRepository()
    issuance = CertificateIssuance(repository, _FailingHasher(seal_error=OSError("no randomness")), _clock())
    with pytest.raises(OSError, match="no randomness"):
        await issuance.issue(V1_RECORD.assessment_id, _Loader())
    assert repository.added == []


async def test_an_existing_certificate_the_hasher_rejects_is_unusable() -> None:
    repository = _ScriptedRepository(lookup=CertificateFound(V1))
    issuance = CertificateIssuance(repository, _FailingHasher(matches=False), _clock())
    result = await issuance.issue(V1_RECORD.assessment_id, _Loader())
    assert result == StoredCertificateUnusable("certificate_hash", RecordRule.MISMATCH)
    assert repository.added == []


# --- Confidentiality ---------------------------------------------------------------------------------------


def test_reprs_show_no_name_score_hash_or_salt(caplog: pytest.LogCaptureFixture) -> None:
    texts = [
        repr(V1_FACTS),
        repr(CertificateIssued(V1)),
        repr(CertificateExisting(V1)),
        repr(CertificateRecordRefused("candidate_name", RecordRule.CHARACTER)),
        repr(StoredCertificateUnusable("certificate_hash", RecordRule.MISMATCH)),
    ]
    for value in ("Maria", "87", "92", "data_engineer", V1_DIGEST[:12], V1_SALT.hex()[:16]):
        assert all(value not in shown for shown in texts), value


async def test_unusable_certificate_log_holds_at_most_a_12_character_prefix(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    repository = _ScriptedRepository(lookup=CertificateFound(_tampered(V1, technical_score=1)))
    await CertificateIssuance(repository, HASHER, _clock()).issue(V1_RECORD.assessment_id, _Loader())
    assert f"id_prefix={V1_DIGEST[:12]}" in caplog.text
    assert V1_DIGEST[:13] not in caplog.text
