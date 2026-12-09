from pydantic import BaseModel, ConfigDict, Field


class TelemetryData(BaseModel):
    paste_count: int = Field(default=0, ge=0)
    tab_switches: int = Field(default=0, ge=0)
    time_spent_seconds: float = Field(default=0.0, ge=0.0)


class ChallengeSubmitRequest(BaseModel):
    challenge_id: str
    solution_code: str
    telemetry: TelemetryData


class ChallengeSubmitResponse(BaseModel):
    attempt_id: str
    technical_score: float
    initial_question: str

    model_config = ConfigDict(from_attributes=True)
