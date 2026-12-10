"""Where certificates are stored (ADR 0004). A port per ADR 0003: repository interfaces live in `application`.

Every read and write answers with one of the result types below, never `None` or a half-built certificate:
a caller matches on the type, so a future result (a removed certificate, once its retention policy is
settled) is a new type here that each caller must then handle, not a silent change of meaning.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from src.domain.entities.certificate import StoredCertificate
from src.domain.exceptions.certificate import RecordRule


@dataclass(frozen=True, slots=True)
class CertificateStored:
    """The certificate was written now."""

    certificate: StoredCertificate


@dataclass(frozen=True, slots=True)
class CertificateAlreadyStored:
    """The assessment already had a certificate: this is the stored one, unchanged. Discard the caller's."""

    certificate: StoredCertificate


@dataclass(frozen=True, slots=True)
class CertificateFound:
    certificate: StoredCertificate


@dataclass(frozen=True, slots=True)
class CertificateNotFound:
    """No certificate, or an identifier that is not 64 lowercase hex characters (then without a query)."""


@dataclass(frozen=True, slots=True)
class StoredCertificateInvalid:
    """The stored data breaks a rule of its format: the field and the rule only, never the value.

    A value the database driver cannot decode into its column's type (text in a timestamp column on SQLite,
    a timestamp past year 9999 on PostgreSQL) is reported with rule `type`.

    The data is never turned into a `StoredCertificate`: a caller cannot use it by mistake. Fail closed: an
    issue answers an error, a verification answers invalid.
    """

    field: str
    rule: RecordRule


type AddResult = CertificateStored | CertificateAlreadyStored | StoredCertificateInvalid
type LookupResult = CertificateFound | CertificateNotFound | StoredCertificateInvalid


class CertificateRepository(Protocol):
    """Stores each certificate once and never changes it: there is no update operation (BR-008, ADR 0004).

    Who checks what. Issuance builds the certificate: it seals the record (`CertificateHasher.seal`) and
    passes the record with exactly the hash and salt the seal returned; ownership, eligibility and the name
    copy are its checks. This store refuses what it could never read back as a valid certificate: a record
    that breaks a structural rule, a malformed hash or salt, and a hash that does not recompute from the
    record and salt (`CertificateHasher.matches`). One certificate per assessment is never replaced, so an
    inconsistent one stored once would leave the assessment without a valid certificate for good.
    """

    async def add_once(self, certificate: StoredCertificate) -> AddResult:
        """Store the certificate, at most one per assessment, atomically.

        When the assessment already has one, written before or by a concurrent call (this very certificate
        included), answers `CertificateAlreadyStored` with that stored certificate and writes nothing: its
        record, salt and hash are never replaced; `StoredCertificateInvalid` when that stored one is invalid.

        Raises, before any query, `InvalidCertificateRecord` when the certificate breaks a structural rule or
        its hash does not recompute from its record and salt (rule `mismatch`). Raises
        `CertificateHashConflict` when another assessment's certificate has the same hash, and
        `CertificateStorageError` when the database refuses the write for any other reason: then nothing was
        stored. Neither has a database error chained to it. Any other database error (a lost connection, a
        timeout) propagates as it is.
        """
        ...

    async def get_by_hash(self, certificate_hash: str) -> LookupResult:
        """`CertificateNotFound` without a query for an identifier that is not 64 lowercase hex characters.

        The certificate is returned as stored: whether its hash recomputes from its record and salt is the
        verification's check (`CertificateHasher.matches`), not this one's.
        """
        ...

    async def get_by_assessment(self, assessment_id: UUID) -> LookupResult:
        """Raises `TypeError`, before any query, when `assessment_id` is not a `UUID`: a caller's bug."""
        ...
