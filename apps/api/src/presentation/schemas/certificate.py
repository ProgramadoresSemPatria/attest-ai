"""Certificate answers: public verification (BR-009) and the candidate's own issue (BR-008), ADR 0004.

`valid` carries only the three public fields (name, track, issue time — no scores); `invalid` carries none.
Every field is listed here explicitly and filled one by one from the verification's public summary, never
from a record or a row.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from src.domain.policies.certificate_record import NAME_MAX_LENGTH
from src.domain.value_objects.track import Track
from src.presentation.schemas.auth import ApiModel


class CertificateSummaryResponse(ApiModel):
    """What the recruiter sees of a valid certificate, and nothing more (BR-009): no scores."""

    candidate_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    track: Track
    issued_at: datetime


class ValidCertificateResponse(ApiModel):
    """The stored certificate matches the hash: its record was not changed. Not proof of who issued it."""

    status: Literal["valid"] = "valid"
    certificate: CertificateSummaryResponse


class InvalidCertificateResponse(ApiModel):
    """Something is stored under the hash but does not match it: no certificate data is shown."""

    status: Literal["invalid"] = "invalid"


CertificateVerificationResponse = Annotated[
    ValidCertificateResponse | InvalidCertificateResponse, Field(discriminator="status")
]


class CertificateIssueRequest(ApiModel):
    """Only the assessment id: everything in the certificate comes from stored data (BR-004, BR-008)."""

    assessment_id: UUID


class IssuedCertificateResponse(ApiModel):
    """The candidate's own certificate: its hash (the verification link's id) and its public summary.

    No salt, no assessment id, no record format and no scores: the same summary the public page shows,
    plus the hash.
    """

    certificate_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    certificate: CertificateSummaryResponse
