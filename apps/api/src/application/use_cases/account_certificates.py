"""The logged-in candidate's own certificates, for their dashboard (BR-008, ADR 0004).

The account comes from the session, never from the request; ownership is the assessment's. Each certificate is
reported valid only when its stored record and salt recompute to its hash (`CertificateHasher.matches`, the
check public verification runs), and then with the fields a list needs: the hash (the verification link and
QR Code), the assessment, the track and the issue time. Anything else is invalid, with the hash and the
assessment only, since an unverified record's fields are not trusted. Nothing here shows a salt, the record
format, the canonical bytes, the name or the scores.

Empty, invalid and unavailable stay apart: an account with no certificate gets an empty list; a certificate
that fails the check stays in the list as invalid; a storage failure propagates and the caller answers an
error, never an empty or valid list. Removal is not built (BR-008, BR-009): nothing here hides or deletes.

Pages are keyset pages, newest first (issue time, then hash, both descending); the cursor is the last listed
hash of this account. Diagnostics hold the first 12 characters of a hash at most (ADR 0004).
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Final, assert_never
from uuid import UUID

from src.application.ports.account_certificates import (
    AccountCertificates,
    OwnedCertificate,
    UnknownCursor,
)
from src.application.ports.certificate import CertificateHasher
from src.application.ports.certificate_repository import (
    CertificateFound,
    CertificateNotFound,
    StoredCertificateInvalid,
)
from src.domain.policies.certificate_record import is_well_formed_certificate_hash
from src.domain.value_objects.track import Track

logger = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE: Final = 20
MAX_PAGE_SIZE: Final = 50
ID_PREFIX_LENGTH: Final = 12


@dataclass(frozen=True, slots=True)
class ListedValid:
    certificate_hash: str
    assessment_id: UUID
    track: Track
    issued_at: datetime


@dataclass(frozen=True, slots=True)
class ListedInvalid:
    certificate_hash: str
    assessment_id: UUID


type ListedCertificate = ListedValid | ListedInvalid


@dataclass(frozen=True, slots=True)
class CertificateList:
    certificates: tuple[ListedCertificate, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class CursorRefused:
    """Not 64 lowercase hex characters, or not one of this account's certificates: one answer for both."""


class ListAccountCertificates:
    def __init__(self, certificates: AccountCertificates, hasher: CertificateHasher) -> None:
        self._certificates = certificates
        self._hasher = hasher

    async def list_page(
        self, account_id: UUID, cursor: str | None = None, limit: int = DEFAULT_PAGE_SIZE
    ) -> CertificateList | CursorRefused:
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError("limit out of range")  # the route bounds it: a caller's bug
        if cursor is not None and not is_well_formed_certificate_hash(cursor):
            return CursorRefused()
        page = await self._certificates.owned_page(account_id, cursor, limit)
        if isinstance(page, UnknownCursor):
            return CursorRefused()
        listed = tuple(entry for owned in page.certificates if (entry := self._entry(owned)) is not None)
        # From the last listed key, even if its row went away: the next page still starts after it.
        next_cursor = page.certificates[-1].certificate_hash if page.has_more else None
        return CertificateList(listed, next_cursor)

    def _entry(self, owned: OwnedCertificate) -> ListedCertificate | None:
        prefix = owned.certificate_hash[:ID_PREFIX_LENGTH]
        lookup = owned.lookup
        match lookup:
            case CertificateNotFound():
                return None  # gone between listing and reading it: storage now, not a certificate
            case StoredCertificateInvalid(field=field, rule=rule):
                logger.warning(
                    "account certificates: integrity=invalid reason=invalid_record field=%s rule=%s "
                    "id_prefix=%s",
                    field,
                    rule.value,
                    prefix,
                )
                return ListedInvalid(owned.certificate_hash, owned.assessment_id)
            case CertificateFound(certificate=stored):
                record = stored.record
                # Against the listed key, as verification checks against the link's identifier (ADR 0004),
                # and the record must name the assessment the account owns.
                if record.assessment_id != owned.assessment_id or not self._hasher.matches(
                    record, stored.salt, owned.certificate_hash
                ):
                    logger.warning(
                        "account certificates: integrity=invalid reason=digest_check_failed id_prefix=%s",
                        prefix,
                    )
                    return ListedInvalid(owned.certificate_hash, owned.assessment_id)
                return ListedValid(
                    owned.certificate_hash, owned.assessment_id, record.track, record.issued_at
                )
            case _:
                assert_never(lookup)
