"""An assessment as its candidate sees it: never the answer key (BR-002) and no score."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from src.application.dto.assessment import StoredAssessment
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.presentation.schemas.challenge import PartResponse, part_response


class AssessmentResponse(BaseModel):
    """`deadline`, `scenario` and `parts` are empty until the challenge is generated."""

    id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None = Field(description="When the challenge time ends, set by the server (BR-017)")
    ended_at: datetime | None
    scenario: str | None
    parts: list[PartResponse]


def assessment_response(assessment: StoredAssessment) -> AssessmentResponse:
    challenge = assessment.challenge
    return AssessmentResponse(
        id=assessment.id,
        track=assessment.track,
        status=assessment.status,
        started_at=assessment.started_at,
        deadline=assessment.deadline,
        ended_at=assessment.ended_at,
        scenario=challenge.scenario if challenge else None,
        parts=[part_response(part) for part in challenge.parts] if challenge else [],
    )
