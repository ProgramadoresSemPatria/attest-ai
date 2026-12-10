from pydantic import BaseModel, Field


class EvaluationResultPayload(BaseModel):
    technical_score: float = Field(..., description="Technical correctness score from 0.0 to 100.0")
    reasoning_score: float = Field(..., description="Reasoning and code quality score from 0.0 to 100.0")
    initial_question: str = Field(
        ...,
        description="The first follow-up interview question to ask the candidate",
    )
