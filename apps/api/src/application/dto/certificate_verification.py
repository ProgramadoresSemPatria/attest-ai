"""What certificate verification answers (ADR 0004, BR-009): valid with the public summary, invalid, or
not found.

A closed set: a caller matches on the type and ends with `assert_never`, so a result added later (a removed
certificate, once its retention is decided) fails the type check at every caller that does not handle it.

"Valid" means consistent: the stored record and salt recompute to the identifier the recruiter holds. It does
not prove who wrote the record (D-10).
"""

from dataclasses import dataclass, field
from datetime import datetime

from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicCertificateSummary:
    """The BR-009 summary of a valid certificate: exactly these six fields, and nothing else.

    Never the salt, the assessment id, the format, the identifier, an account id or any assessment data. Built
    field by field from a record that verified, never by copying a record or a row wholesale. No field shows
    in the repr: the name and scores are candidate data, kept out of logs and tracebacks.
    """

    candidate_name: str = field(repr=False)
    track: Track = field(repr=False)
    issued_at: datetime = field(repr=False)
    technical_score: int = field(repr=False)
    reasoning_score: int = field(repr=False)
    independence_score: int = field(repr=False)


@dataclass(frozen=True, slots=True)
class VerificationValid:
    """The stored certificate recomputes to the identifier: its public summary."""

    summary: PublicCertificateSummary


@dataclass(frozen=True, slots=True)
class VerificationInvalid:
    """Something is stored under the identifier, but it does not recompute to it or breaks a rule of its
    format.

    Carries nothing from the stored data: a record that failed verification is never shown, not even marked
    invalid.
    """


@dataclass(frozen=True, slots=True)
class VerificationNotFound:
    """Nothing is stored under the identifier, or the identifier is not 64 lowercase hex characters."""


type VerificationResult = VerificationValid | VerificationInvalid | VerificationNotFound
