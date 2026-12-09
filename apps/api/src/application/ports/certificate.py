from dataclasses import dataclass, field
from typing import Protocol

from src.domain.entities.certificate import CertificateRecord


@dataclass(frozen=True, slots=True)
class SealedCertificate:
    """What sealing a record yields: the certificate hash and the salt that went into it (ADR 0004).

    Both are stored with the record; the salt never leaves the server. Neither shows in the repr: the hash is
    a bearer link, and logs hold at most its first 12 characters (ADR 0004).
    """

    certificate_hash: str = field(repr=False)
    salt: bytes = field(repr=False)


class CertificateHasher(Protocol):
    """Computes and checks the certificate hash of a canonical record (ADR 0004).

    A matching hash shows the stored record is consistent with the identifier: it does not prove who wrote
    the record (D-10).
    """

    def seal(self, record: CertificateRecord) -> SealedCertificate:
        """Validate the record for issue and hash it with a fresh random salt. Stores nothing.

        Two calls with the same record give different results. Raises `InvalidCertificateRecord` when the
        record breaks a rule.
        """
        ...

    def matches(self, record: CertificateRecord, salt: bytes, certificate_hash: str) -> bool:
        """Whether a stored record and salt recompute to the hash.

        Returns False, without raising, for malformed input and invalid stored data: an identifier that is
        not 64 lowercase hex characters, a salt that is not 32 `bytes`, an argument that is not a
        `CertificateRecord`, and a record whose fields break a rule of its format, a malformed `tzinfo`
        included (one whose `utcoffset()` raises what `datetime` documents for that).

        Propagates, uncaught, a programming error or a broken object invariant, which no stored data can
        cause: a record built without running its constructor (a missing slot raises `AttributeError`), or a
        `tzinfo` that raises anything else. No exception is suppressed broadly.
        """
        ...
