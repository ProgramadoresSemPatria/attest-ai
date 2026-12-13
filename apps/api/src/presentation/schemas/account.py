"""The candidate's own name (BR-009, ADR 0004): read and written only by its account, never public."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from src.domain.policies.certificate_record import NAME_MAX_LENGTH
from src.domain.value_objects.track import Track
from src.presentation.schemas.auth import ApiModel


class CandidateNameRequest(ApiModel):
    # A string up to 4x the limit gets through here: `check_candidate_name` decides and names the rule.
    name: str = Field(max_length=NAME_MAX_LENGTH * 4)


class CandidateNameResponse(ApiModel):
    """None until the candidate saves one."""

    name: str | None


CertificateHash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ValidAccountCertificate(ApiModel):
    """Its stored record recomputes to its hash: the fields a list, a link and a QR Code need."""

    integrity: Literal["valid"] = "valid"
    certificate_hash: CertificateHash
    assessment_id: UUID
    track: Track
    issued_at: datetime


class InvalidAccountCertificate(ApiModel):
    """Stored under the hash but failing the check: no field of its record is shown."""

    integrity: Literal["invalid"] = "invalid"
    certificate_hash: CertificateHash
    assessment_id: UUID


AccountCertificate = Annotated[
    ValidAccountCertificate | InvalidAccountCertificate, Field(discriminator="integrity")
]


class AccountCertificatesResponse(ApiModel):
    """One page, newest first. `next_cursor` is opaque to the client and None on the last page."""

    items: list[AccountCertificate]
    next_cursor: str | None
