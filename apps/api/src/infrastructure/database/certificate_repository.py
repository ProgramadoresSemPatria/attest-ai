"""`CertificateRepository` on SQLAlchemy (ADR 0004). Each method runs in its own transaction.

Writes: a certificate is checked before any query, for structure and for consistency (its hash recomputes from
its record and salt), then inserted with `ON CONFLICT DO NOTHING`. That skips only a clash on a unique key
(the assessment, or the hash, which is the primary key), waiting for a concurrent writer to commit first; what
was clashed with is then read from the stored data. Every other constraint (a CHECK, a trigger) fails it.

Reads: rows are untrusted input. A row is checked for types before it becomes a record, then against the rules
of its format, and a row that fails, a value the driver cannot decode included, is answered
`StoredCertificateInvalid`, never a certificate.

Database errors carry stored values in their text (PostgreSQL's DETAIL quotes the failing row or key, and
SQLite's decoders quote the value they could not parse). Errors this module classifies are raised as its own
exceptions outside the `except` block, so no database error is chained to them.
"""

import re
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import ColumnElement, Insert, and_, or_, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.ports.account_certificates import (
    OwnedCertificate,
    OwnedCertificatePage,
    UnknownCursor,
)
from src.application.ports.certificate import CertificateHasher
from src.application.ports.certificate_repository import (
    AddResult,
    CertificateAlreadyStored,
    CertificateFound,
    CertificateNotFound,
    CertificateStored,
    LookupResult,
    StoredCertificateInvalid,
)
from src.domain.entities.certificate import CertificateRecord, StoredCertificate
from src.domain.exceptions.certificate import (
    CertificateHashConflict,
    CertificateStorageError,
    InvalidCertificateRecord,
    RecordRule,
)
from src.domain.policies.certificate_record import (
    check_structure,
    is_valid_salt,
    is_well_formed_certificate_hash,
)
from src.domain.value_objects.track import Track
from src.infrastructure.database.models import AssessmentRow, CertificateRow
from src.utils.time import as_utc

# What a driver or SQLAlchemy result processor raises for a stored value it cannot turn into the column's
# Python type: SQLite's datetime and UUID parsers raise ValueError for text and TypeError for a number;
# asyncpg raises OverflowError for a timestamp past `datetime.max`. Caught only around fetching a row, never
# around building a statement or mapping a row, so a programming error elsewhere still propagates.
_DECODE_ERRORS: Final = (ValueError, TypeError, OverflowError)

# Driver metadata copied into `CertificateStorageError`: identifiers only, never a message or DETAIL.
_IDENTIFIER = re.compile(r"[A-Za-z0-9_]{1,63}")


class SqlCertificateRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], hasher: CertificateHasher) -> None:
        self._sessions = sessions
        self._hasher = hasher

    async def add_once(self, certificate: StoredCertificate) -> AddResult:
        self._check_before_write(certificate)
        refused: IntegrityError | None = None
        try:
            async with self._sessions.begin() as session:
                statement = _insert_once(session, certificate)
                inserted = (await session.execute(statement)).scalar_one_or_none() is not None
        except IntegrityError as error:
            refused = error
        # Raised outside the `except` block, so no database error is chained to it. A unique-key clash never
        # gets here (it is skipped), so this is another constraint: never a successful result.
        if refused is not None:
            sqlstate, constraint = _driver_metadata(refused)
            raise CertificateStorageError("integrity", sqlstate=sqlstate, constraint=constraint)
        if inserted:
            return CertificateStored(certificate)
        return await self._skipped(certificate)

    async def get_by_hash(self, certificate_hash: str) -> LookupResult:
        if not is_well_formed_certificate_hash(certificate_hash):
            return CertificateNotFound()
        return await self._lookup(CertificateRow.certificate_hash == certificate_hash)

    async def get_by_assessment(self, assessment_id: UUID) -> LookupResult:
        if not isinstance(assessment_id, UUID):
            raise TypeError("assessment_id must be a UUID")
        return await self._lookup(CertificateRow.assessment_id == assessment_id)

    async def owned_page(
        self, account_id: UUID, after: str | None, limit: int
    ) -> OwnedCertificatePage | UnknownCursor:
        """`AccountCertificates`: the account's certificates through their assessments, newest first.

        The ownership query fetches only the hash and the assessment id, ordering and the cursor's position
        compared in SQL, so one undecodable row neither hides nor breaks the others: each row is then read and
        checked as `get_by_hash` does, and one that fails is answered `StoredCertificateInvalid`.
        """
        if not isinstance(account_id, UUID):
            raise TypeError("account_id must be a UUID")
        if limit < 1:
            raise ValueError("limit must be positive")
        owned = (
            select(CertificateRow.certificate_hash, AssessmentRow.id)
            .join(AssessmentRow, AssessmentRow.id == CertificateRow.assessment_id)
            .where(AssessmentRow.account_id == account_id)
        )
        async with self._sessions() as session:
            if after is not None:
                cursor = await session.scalar(
                    select(CertificateRow.certificate_hash)
                    .join(AssessmentRow, AssessmentRow.id == CertificateRow.assessment_id)
                    .where(AssessmentRow.account_id == account_id, CertificateRow.certificate_hash == after)
                )
                if cursor is None:
                    return UnknownCursor()
                cursor_issued_at = (
                    select(CertificateRow.issued_at)
                    .where(CertificateRow.certificate_hash == after)
                    .scalar_subquery()
                )
                owned = owned.where(
                    or_(
                        CertificateRow.issued_at < cursor_issued_at,
                        and_(
                            CertificateRow.issued_at == cursor_issued_at,
                            CertificateRow.certificate_hash < after,
                        ),
                    )
                )
            statement = owned.order_by(
                CertificateRow.issued_at.desc(), CertificateRow.certificate_hash.desc()
            ).limit(limit + 1)
            keys = [(row[0], row[1]) for row in (await session.execute(statement)).all()]
        has_more = len(keys) > limit
        certificates: list[OwnedCertificate] = []
        for certificate_hash, assessment_id in keys[:limit]:
            if not is_well_formed_certificate_hash(certificate_hash):
                # The column's CHECK keeps 64 characters, not the alphabet. A key that cannot be a
                # verification link is a storage fault: an error, never a listed certificate.
                raise CertificateStorageError("malformed_listed_hash")
            owning_assessment = _exact_uuid(assessment_id)
            if owning_assessment is None:
                raise CertificateStorageError("undecodable_assessment_id")
            # One read per listed row (at most `limit`), through the same decoding and checks as a lookup.
            lookup = await self._lookup(CertificateRow.certificate_hash == certificate_hash)
            certificates.append(OwnedCertificate(certificate_hash, owning_assessment, lookup))
        return OwnedCertificatePage(tuple(certificates), has_more)

    def _check_before_write(self, certificate: StoredCertificate) -> None:
        """Refuse, before any query, what could not be read back as a valid, consistent certificate.

        One certificate per assessment, never changed: a stored inconsistent one could never be replaced.
        """
        if type(certificate) is not StoredCertificate:
            raise InvalidCertificateRecord("certificate", RecordRule.TYPE)
        check_structure(certificate.record)
        if not is_valid_salt(certificate.salt):
            rule = RecordRule.LENGTH if type(certificate.salt) is bytes else RecordRule.TYPE
            raise InvalidCertificateRecord("salt", rule)
        if not is_well_formed_certificate_hash(certificate.certificate_hash):
            raise InvalidCertificateRecord("certificate_hash", RecordRule.PATTERN)
        # The hasher's own check: the canonical serialization and the hash are computed in one place only.
        if not self._hasher.matches(certificate.record, certificate.salt, certificate.certificate_hash):
            raise InvalidCertificateRecord("certificate_hash", RecordRule.MISMATCH)

    async def _skipped(self, certificate: StoredCertificate) -> AddResult:
        """The insert clashed on a unique key and wrote nothing: say which, from the stored data.

        The assessment's own certificate (committed before, or by a concurrent call the insert waited for,
        this very certificate included) is the answer, unchanged. Otherwise the hash belongs to another
        assessment's certificate: a conflict, never a success.
        """
        stored = await self._lookup(CertificateRow.assessment_id == certificate.record.assessment_id)
        if isinstance(stored, CertificateFound):
            return CertificateAlreadyStored(stored.certificate)
        if isinstance(stored, StoredCertificateInvalid):
            return stored
        same_hash = await self._lookup(CertificateRow.certificate_hash == certificate.certificate_hash)
        if not isinstance(same_hash, CertificateNotFound):
            raise CertificateHashConflict
        # Skipped yet no clashing row: never reported as stored (fail closed).
        raise CertificateStorageError("conflict_without_row")

    async def _lookup(self, condition: ColumnElement[bool]) -> LookupResult:
        statement = select(CertificateRow).where(condition)
        undecodable = False
        async with self._sessions() as session:
            try:
                row: CertificateRow | None = await session.scalar(statement)
            except _DECODE_ERRORS:
                undecodable = True
        if undecodable:
            return await self._undecodable(condition)
        return CertificateNotFound() if row is None else _to_result(row)

    async def _undecodable(self, condition: ColumnElement[bool]) -> StoredCertificateInvalid:
        """Name the column whose stored value cannot be decoded: each one is fetched alone.

        Reached only after fetching the row raised a decoding error. If no single column fails, that error was
        not stored data, and fetching the whole row again lets it propagate as it is.
        """
        for column in CertificateRow.__table__.columns:
            statement = select(column).where(condition)
            failed = False
            async with self._sessions() as session:
                try:
                    await session.scalar(statement)
                except _DECODE_ERRORS:
                    failed = True
            if failed:
                return StoredCertificateInvalid(column.key, RecordRule.TYPE)
        async with self._sessions() as session:
            await session.scalar(select(CertificateRow).where(condition))
        raise CertificateStorageError("undecodable_row_not_reproduced")


def _insert_once(session: AsyncSession, certificate: StoredCertificate) -> Insert:
    """`INSERT ... ON CONFLICT DO NOTHING RETURNING`: no row back when skipped.

    No conflict target: a clash on either unique key (the assessment, the hash) is skipped, including one
    with a concurrent uncommitted insert, which the database waits for. Other constraints still fail it.
    """
    dialect = session.get_bind().dialect.name
    values = _row_values(certificate)
    if dialect == "postgresql":
        return (
            postgresql.insert(CertificateRow)
            .values(values)
            .on_conflict_do_nothing()
            .returning(CertificateRow.certificate_hash)
        )
    if dialect == "sqlite":
        return (
            sqlite.insert(CertificateRow)
            .values(values)
            .on_conflict_do_nothing()
            .returning(CertificateRow.certificate_hash)
        )
    raise CertificateStorageError("unsupported_database")


def _row_values(certificate: StoredCertificate) -> dict[str, object]:
    record = certificate.record
    return {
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


def _driver_metadata(error: IntegrityError) -> tuple[str | None, str | None]:
    """The SQLSTATE (or SQLite's error name) and the constraint name, when the driver reports them.

    Read from attributes, never from the message: asyncpg sets `sqlstate` on SQLAlchemy's adapted error and
    `constraint_name` on its own error, chained under it; sqlite3 sets `sqlite_errorname`.
    """
    sqlstate: str | None = None
    constraint: str | None = None
    seen: set[int] = set()
    current: BaseException | None = error.orig
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        sqlstate = sqlstate or _identifier(getattr(current, "sqlstate", None))
        sqlstate = sqlstate or _identifier(getattr(current, "sqlite_errorname", None))
        constraint = constraint or _identifier(getattr(current, "constraint_name", None))
        current = current.__cause__ or current.__context__
    return sqlstate, constraint


def _identifier(value: object) -> str | None:
    return value if type(value) is str and _IDENTIFIER.fullmatch(value) else None


def _to_result(row: CertificateRow) -> CertificateFound | StoredCertificateInvalid:
    """A row as a certificate, or the first field that breaks a rule.

    Consistency of the hash with the record and salt is not checked here: verification recomputes it
    (`CertificateHasher.matches`), and writes through `add_once` are checked for it before they are stored.
    """
    assessment_id = _exact_uuid(row.assessment_id)
    if assessment_id is None:
        return StoredCertificateInvalid("assessment_id", RecordRule.TYPE)
    # Each value is checked for its declared type before it goes into a record, so no record or certificate
    # ever holds a value of another type. The rules themselves are the domain policy's, run below.
    for field, value, expected in (
        ("candidate_name", row.candidate_name, str),
        ("format", row.format, str),
        ("independence_score", row.independence_score, int),
        ("issued_at", row.issued_at, datetime),
        ("reasoning_score", row.reasoning_score, int),
        ("technical_score", row.technical_score, int),
        ("track", row.track, str),
        ("certificate_hash", row.certificate_hash, str),
        ("salt", row.salt, bytes),
    ):
        if type(value) is not expected:
            return StoredCertificateInvalid(field, RecordRule.TYPE)
    track = _track(row.track)
    if track is None:
        return StoredCertificateInvalid("track", RecordRule.UNSUPPORTED)

    record = CertificateRecord(
        assessment_id=assessment_id,
        candidate_name=row.candidate_name,
        format=row.format,
        independence_score=row.independence_score,
        issued_at=as_utc(row.issued_at),
        reasoning_score=row.reasoning_score,
        technical_score=row.technical_score,
        track=track,
    )
    try:
        check_structure(record)
    except InvalidCertificateRecord as error:
        return StoredCertificateInvalid(error.field, error.rule)
    if not is_valid_salt(row.salt):
        return StoredCertificateInvalid("salt", RecordRule.LENGTH)
    if not is_well_formed_certificate_hash(row.certificate_hash):
        return StoredCertificateInvalid("certificate_hash", RecordRule.PATTERN)
    return CertificateFound(
        StoredCertificate(record=record, certificate_hash=row.certificate_hash, salt=row.salt)
    )


def _exact_uuid(value: object) -> UUID | None:
    """An exact `uuid.UUID`, or None for a value that is not a UUID.

    asyncpg returns its own UUID subclass for a native PostgreSQL `uuid` column, and SQLAlchemy passes it
    through; the record's rules accept only `uuid.UUID` itself (ADR 0004). The same 128 bits, rebuilt here at
    the storage boundary, so the domain rule stays strict.
    """
    if not isinstance(value, UUID):
        return None
    return value if type(value) is UUID else UUID(int=value.int)


def _track(value: str) -> Track | None:
    try:
        return Track(value)
    except ValueError:
        return None
