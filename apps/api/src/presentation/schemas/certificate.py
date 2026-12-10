"""Public certificate verification answers (BR-009, ADR 0004).

`valid` carries exactly the six public fields; `invalid` carries none. Every field is listed here explicitly
and filled one by one from the verification's public summary, never from a record or a row.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from src.domain.policies.certificate_record import NAME_MAX_LENGTH, SCORE_MAX, SCORE_MIN
from src.domain.value_objects.track import Track
from src.presentation.schemas.auth import ApiModel

Score = Annotated[int, Field(ge=SCORE_MIN, le=SCORE_MAX)]


class CertificateSummaryResponse(ApiModel):
    """What the recruiter sees of a valid certificate, and nothing more (BR-009)."""

    candidate_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    track: Track
    issued_at: datetime
    technical_score: Score
    reasoning_score: Score
    independence_score: Score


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
