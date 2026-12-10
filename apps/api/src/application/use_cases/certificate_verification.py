"""Verify a certificate by its hash (ADR 0004, BR-008, BR-009).

The identifier comes from a public link: untrusted, and never normalized. Storage answers the certificate as
stored; whether it recomputes to the identifier is checked here, through `CertificateHasher.matches`.

What a result means:

- Valid: the stored record and salt recompute to the identifier. Integrity only: it does not prove who wrote
  the record, which is D-10. Nothing here may describe it as signed or authentic.
- Invalid: something is stored under the identifier but fails that check or a rule of its format.
- Not found: nothing is stored under it, or it is not 64 lowercase hex characters (then without a lookup).

A result describes storage at the moment of the call. It can change later (a removal, once built, turns a
valid certificate into not found), so a caller that caches it owns its expiry and invalidation.

A failure to read storage or to compute the hash is neither not found nor invalid: it propagates, and the
caller answers an error. Never valid.

Diagnostics hold the outcome, a reason, a field and a rule name, and the first 12 characters of a well-formed
identifier; never the whole identifier, the salt, the canonical bytes or a record field (ADR 0004).
"""

import logging
from typing import Final, assert_never

from src.application.dto.certificate_verification import (
    PublicCertificateSummary,
    VerificationInvalid,
    VerificationNotFound,
    VerificationResult,
    VerificationValid,
)
from src.application.ports.certificate import CertificateHasher
from src.application.ports.certificate_repository import (
    CertificateFound,
    CertificateNotFound,
    CertificateRepository,
    StoredCertificateInvalid,
)
from src.domain.entities.certificate import CertificateRecord, StoredCertificate
from src.domain.policies.certificate_record import is_well_formed_certificate_hash

logger = logging.getLogger(__name__)

ID_PREFIX_LENGTH: Final = 12


class CertificateVerification:
    """Answers valid, invalid or not found for a certificate hash. Reads only; never writes or repairs."""

    def __init__(self, certificates: CertificateRepository, hasher: CertificateHasher) -> None:
        self._certificates = certificates
        self._hasher = hasher

    async def verify(self, certificate_hash: str) -> VerificationResult:
        # A malformed identifier comes from the request: not found, with no lookup and no log line, so a
        # client can neither reach storage nor flood the log with it.
        if not is_well_formed_certificate_hash(certificate_hash):
            return VerificationNotFound()
        prefix = certificate_hash[:ID_PREFIX_LENGTH]

        lookup = await self._certificates.get_by_hash(certificate_hash)
        match lookup:
            case CertificateNotFound():
                logger.debug("certificate verification: outcome=not_found id_prefix=%s", prefix)
                return VerificationNotFound()
            case StoredCertificateInvalid(field=field, rule=rule):
                logger.warning(
                    "certificate verification: outcome=invalid reason=invalid_record field=%s rule=%s "
                    "id_prefix=%s",
                    field,
                    rule.value,
                    prefix,
                )
                return VerificationInvalid()
            case CertificateFound(certificate=stored):
                return self._check(stored, certificate_hash, prefix)
            case _:
                assert_never(lookup)

    def _check(self, stored: StoredCertificate, certificate_hash: str, prefix: str) -> VerificationResult:
        # Against the identifier the recruiter holds, never the stored copy of it (ADR 0004).
        if not self._hasher.matches(stored.record, stored.salt, certificate_hash):
            logger.warning(
                "certificate verification: outcome=invalid reason=digest_check_failed id_prefix=%s", prefix
            )
            return VerificationInvalid()
        logger.debug("certificate verification: outcome=valid id_prefix=%s", prefix)
        return VerificationValid(_public_summary(stored.record))


def _public_summary(record: CertificateRecord) -> PublicCertificateSummary:
    """The BR-009 fields, copied one by one from a record that verified."""
    return PublicCertificateSummary(
        candidate_name=record.candidate_name,
        track=record.track,
        issued_at=record.issued_at,
        technical_score=record.technical_score,
        reasoning_score=record.reasoning_score,
        independence_score=record.independence_score,
    )
