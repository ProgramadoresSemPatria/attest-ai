"""The certificate hash: SHA-256 over the canonical record v1 and a 32-byte salt (ADR 0004).

Standard library only. The hash shows a stored record is consistent with the identifier a recruiter holds; it
is not a signature and does not prove who wrote the record (D-10).
"""

import hashlib
import hmac
import logging
import secrets
from datetime import datetime

from src.application.ports.certificate import SealedCertificate
from src.domain.entities.certificate import CertificateRecord
from src.domain.exceptions.certificate import InvalidCertificateRecord
from src.domain.policies.certificate_record import (
    SALT_LENGTH,
    check_for_issue,
    check_structure,
    is_valid_salt,
    is_well_formed_certificate_hash,
)

logger = logging.getLogger(__name__)

_HASH_PREFIX_LENGTH = 12


def _canonical_bytes(record: CertificateRecord) -> bytes:
    """The canonical serialization of a record that passed `check_structure`.

    Private: it does not validate, so only `seal` and `matches` call it, each after the checks pass.

    Keys in byte order, no whitespace between tokens, strings escaping only `"` and `\\`, integers in shortest
    decimal form, UTF-8 without a byte-order mark. The structural checks keep control characters out, so
    every other character is written as itself.
    """
    parts = (
        f'{{"assessment_id":{_string(str(record.assessment_id))}',
        f'"candidate_name":{_string(record.candidate_name)}',
        f'"format":{_string(record.format)}',
        f'"independence_score":{record.independence_score:d}',
        f'"issued_at":{_string(_timestamp(record.issued_at))}',
        f'"reasoning_score":{record.reasoning_score:d}',
        f'"technical_score":{record.technical_score:d}',
        f'"track":{_string(record.track.value)}}}',
    )
    return ",".join(parts).encode("utf-8")


def compute_certificate_hash(canonical: bytes, salt: bytes) -> str:
    return hashlib.sha256(canonical + salt).hexdigest()


class Sha256CertificateHasher:
    """`CertificateHasher` with SHA-256 and a salt from `secrets`."""

    def seal(self, record: CertificateRecord) -> SealedCertificate:
        checked = check_for_issue(record)
        salt = secrets.token_bytes(SALT_LENGTH)
        return SealedCertificate(compute_certificate_hash(_canonical_bytes(checked), salt), salt)

    def matches(self, record: CertificateRecord, salt: bytes, certificate_hash: str) -> bool:
        # A malformed identifier comes from the request: refused without a log line, so a client cannot
        # flood the log. The verification use case checks it before any lookup and should never get here.
        if not is_well_formed_certificate_hash(certificate_hash):
            return False
        # From here the identifier is well formed and the salt and record come from storage: a refusal is a
        # storage fault worth a warning. Only constants and a 12-character lowercase hex prefix are logged.
        prefix = certificate_hash[:_HASH_PREFIX_LENGTH]
        if not is_valid_salt(salt):
            logger.warning("certificate verification refused: reason=malformed_salt id_prefix=%s", prefix)
            return False
        try:
            checked = check_structure(record)
        except InvalidCertificateRecord as error:
            logger.warning(
                "certificate verification refused: reason=invalid_record field=%s rule=%s id_prefix=%s",
                error.field,
                error.rule.value,
                prefix,
            )
            return False
        computed = compute_certificate_hash(_canonical_bytes(checked), salt)
        return hmac.compare_digest(computed, certificate_hash)


def _string(value: str) -> str:
    # Backslash first, so the backslashes added for quotes are not escaped again.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _timestamp(value: datetime) -> str:
    # Explicit zero padding: `strftime("%Y")` pads years below 1000 on some platforms and not on others.
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}Z"
    )
