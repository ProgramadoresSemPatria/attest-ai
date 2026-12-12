"""The certificate part of issuing (ADR 0004, BR-008): return the stored certificate, or seal and store one.

An internal application service, not an authorization boundary: it checks no ownership and trusts its caller.
Only the issue use case calls it, after resolving the logged-in account and checking that the account owns
the assessment (another account's assessment answers not found, before anything about a certificate is
revealed). No route calls it directly. What it does, in order:

1. Look the assessment's certificate up. A stored one is returned, after its hash is recomputed from its
   record and salt; nothing is sealed or stored again. A stored one that fails is reported, never replaced.
2. Only when none is stored, ask the caller for the record's facts (`IssuanceFacts`): the caller checks
   eligibility against the assessment (finished interview, report, passing result) and copies the account's
   name. The caller answers None when the assessment cannot be certified. No score is computed here.
3. Build the canonical record, with the issue time in UTC truncated to whole seconds, seal it and store it
   once. A concurrent call that stored first wins: its certificate is checked the same way and returned.

What the caller guarantees: `load_facts` returns only authoritative server-side data, the assessment's
stored final scores and the account's stored name, never anything from the request (BR-004); and a finished
assessment's result never changes afterwards, so the facts copied at issue stay the assessment's facts.

Never generates a second certificate for an assessment and never overwrites one, an invalid or corrupted
stored certificate included. An operational failure (the database, the hasher, `load_facts`) propagates and
nothing is issued.

Results carry the stored certificate, whose repr shows no hash, salt or record field; diagnostics name a
reason, a field and a rule, and at most the first 12 characters of the identifier (ADR 0004).
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from src.application.ports.certificate import CertificateHasher
from src.application.ports.certificate_repository import (
    CertificateAlreadyStored,
    CertificateFound,
    CertificateNotFound,
    CertificateRepository,
    CertificateStored,
    StoredCertificateInvalid,
)
from src.domain.entities.certificate import CERTIFICATE_FORMAT_V1, CertificateRecord, StoredCertificate
from src.domain.exceptions.certificate import InvalidCertificateRecord, RecordRule
from src.domain.value_objects.track import Track

logger = logging.getLogger(__name__)

_HASH_PREFIX_LENGTH = 12


@dataclass(frozen=True, slots=True, kw_only=True)
class IssuanceFacts:
    """What the caller copies from the assessment and the account into a new certificate.

    The scores are the assessment's final, authoritative ones (BR-004, BR-007); the name is the account's,
    copied as it is at issue and never updated afterwards (ADR 0004). No field shows in the repr.
    """

    candidate_name: str = field(repr=False)
    track: Track = field(repr=False)
    technical_score: int = field(repr=False)
    reasoning_score: int = field(repr=False)
    independence_score: int = field(repr=False)


@dataclass(frozen=True, slots=True)
class CertificateIssued:
    """A certificate was sealed and stored by this call."""

    certificate: StoredCertificate


@dataclass(frozen=True, slots=True)
class CertificateExisting:
    """The assessment already had a certificate, stored before or by a concurrent call: this is it."""

    certificate: StoredCertificate


@dataclass(frozen=True, slots=True)
class CertificateNotIssuable:
    """The caller found the assessment not eligible: nothing was sealed or stored."""


@dataclass(frozen=True, slots=True)
class CertificateRecordRefused:
    """The facts break a record rule at issue (a name, a score): the field and the rule, never the value."""

    field: str
    rule: RecordRule


@dataclass(frozen=True, slots=True)
class StoredCertificateUnusable:
    """The stored certificate is invalid or its hash does not recompute: fail closed, never replaced.

    The field and the rule only. A certificate is never sealed again for this assessment (BR-008).
    """

    field: str
    rule: RecordRule


type IssueResult = (
    CertificateIssued
    | CertificateExisting
    | CertificateNotIssuable
    | CertificateRecordRefused
    | StoredCertificateUnusable
)

FactsLoader = Callable[[], Awaitable[IssuanceFacts | None]]


class CertificateIssuance:
    def __init__(
        self, repository: CertificateRepository, hasher: CertificateHasher, clock: Callable[[], datetime]
    ) -> None:
        self._repository = repository
        self._hasher = hasher
        self._clock = clock

    async def issue(self, assessment_id: UUID, load_facts: FactsLoader) -> IssueResult:
        """The assessment's certificate, existing or new. `load_facts` is awaited only when none is stored.

        Propagates, failing closed with nothing issued: `CertificateHashConflict`, `CertificateStorageError`,
        a database error, and any exception `load_facts` raises.
        """
        existing = await self._repository.get_by_assessment(assessment_id)
        if isinstance(existing, StoredCertificateInvalid):
            return self._unusable(existing.field, existing.rule, None)
        if isinstance(existing, CertificateFound):
            return self._checked(assessment_id, existing.certificate)
        if not isinstance(existing, CertificateNotFound):
            raise TypeError("unexpected repository result")

        facts = await load_facts()
        if facts is None:
            return CertificateNotIssuable()
        if type(facts) is not IssuanceFacts:
            raise TypeError("load_facts must return IssuanceFacts or None")
        record = CertificateRecord(
            assessment_id=assessment_id,
            candidate_name=facts.candidate_name,
            format=CERTIFICATE_FORMAT_V1,
            independence_score=facts.independence_score,
            issued_at=_issue_time(self._clock()),
            reasoning_score=facts.reasoning_score,
            technical_score=facts.technical_score,
            track=facts.track,
        )
        refused: InvalidCertificateRecord | None = None
        try:
            sealed = self._hasher.seal(record)
        except InvalidCertificateRecord as error:
            refused = error
        if refused is not None:
            return CertificateRecordRefused(refused.field, refused.rule)

        added = await self._repository.add_once(
            StoredCertificate(record=record, certificate_hash=sealed.certificate_hash, salt=sealed.salt)
        )
        if isinstance(added, CertificateStored):
            return CertificateIssued(added.certificate)
        if isinstance(added, CertificateAlreadyStored):
            return self._checked(assessment_id, added.certificate)
        if isinstance(added, StoredCertificateInvalid):
            return self._unusable(added.field, added.rule, None)
        raise TypeError("unexpected repository result")

    def _checked(
        self, assessment_id: UUID, certificate: StoredCertificate
    ) -> CertificateExisting | StoredCertificateUnusable:
        """A stored certificate is returned only for this assessment and only if its hash recomputes."""
        identifier = certificate.certificate_hash
        if certificate.record.assessment_id != assessment_id:
            return self._unusable("assessment_id", RecordRule.MISMATCH, identifier)
        if not self._hasher.matches(certificate.record, certificate.salt, identifier):
            return self._unusable("certificate_hash", RecordRule.MISMATCH, identifier)
        return CertificateExisting(certificate)

    def _unusable(self, field: str, rule: RecordRule, identifier: str | None) -> StoredCertificateUnusable:
        prefix = identifier[:_HASH_PREFIX_LENGTH] if identifier is not None else "none"
        logger.warning(
            "certificate issue refused: reason=stored_certificate_unusable field=%s rule=%s id_prefix=%s",
            field,
            rule.value,
            prefix,
        )
        return StoredCertificateUnusable(field, rule)


def _issue_time(now: datetime) -> datetime:
    """UTC, truncated to whole seconds: the stored value is the hashed one (ADR 0004).

    A naive time is passed through unchanged, and the record rules refuse it (rule `timezone`).
    """
    if now.tzinfo is None:
        return now
    return now.astimezone(UTC).replace(microsecond=0)
