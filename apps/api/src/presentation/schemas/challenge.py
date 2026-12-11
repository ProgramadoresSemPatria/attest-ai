from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.domain.value_objects.track import Track


class ChallengeBase(BaseModel):
    track: Track = Field(..., description="Challenge track (BR-001)")


class ChallengeCreate(ChallengeBase):
    seed: int
    scenario: str
    dataset_payload: str


class ChallengeResponse(ChallengeBase):
    id: str
    seed: int
    scenario: str
    dataset: str
    created_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
