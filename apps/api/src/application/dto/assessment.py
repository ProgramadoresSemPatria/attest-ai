from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.application.dto.challenge import GeneratedChallenge
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredAssessment:
    """An account's assessment as stored. `challenge` holds the answer key: out of the repr (BR-002).

    `challenge` and `deadline` are None until the challenge is generated.
    """

    id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None
    ended_at: datetime | None
    challenge: GeneratedChallenge | None = field(repr=False)
