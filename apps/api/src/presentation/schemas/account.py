"""The candidate's own name (BR-009, ADR 0004): read and written only by its account, never public."""

from pydantic import Field

from src.domain.policies.certificate_record import NAME_MAX_LENGTH
from src.presentation.schemas.auth import ApiModel


class CandidateNameRequest(ApiModel):
    # A string up to 4x the limit gets through here: `check_candidate_name` decides and names the rule.
    name: str = Field(max_length=NAME_MAX_LENGTH * 4)


class CandidateNameResponse(ApiModel):
    """None until the candidate saves one."""

    name: str | None
