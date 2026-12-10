from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChallengeBase(BaseModel):
    track: str = Field(..., description="Trilha do desafio: Data Engineer, Full Stack Engineer, AI Engineer")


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
