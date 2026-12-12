"""An account's own certificates, a page at a time (BR-008, ADR 0004). A port per ADR 0003.

Ownership is the assessment's: a certificate belongs to the account its assessment belongs to (there is no
account column on a certificate). The store lists only those, newest first, and answers each one as
storage holds it; whether it recomputes to its hash is the caller's check (`CertificateHasher.matches`), as
for verification.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from src.application.ports.certificate_repository import LookupResult


@dataclass(frozen=True, slots=True)
class OwnedCertificate:
    """One listed certificate: its key and owning assessment, from the ownership query, and the stored row.

    `lookup` is `CertificateNotFound` only when the row went away between listing and reading it.
    """

    certificate_hash: str
    assessment_id: UUID
    lookup: LookupResult


@dataclass(frozen=True, slots=True)
class OwnedCertificatePage:
    certificates: tuple[OwnedCertificate, ...]
    has_more: bool


@dataclass(frozen=True, slots=True)
class UnknownCursor:
    """The cursor is not one of this account's certificates: the same answer for any other hash."""


class AccountCertificates(Protocol):
    async def owned_page(
        self, account_id: UUID, after: str | None, limit: int
    ) -> OwnedCertificatePage | UnknownCursor:
        """At most `limit` certificates of the account, ordered by issue time then hash, both descending.

        `after` is a certificate hash this account owns: the page starts after it in that order. The order is
        compared in the database, so a row's stored values are decoded only when it is read.
        """
        ...
