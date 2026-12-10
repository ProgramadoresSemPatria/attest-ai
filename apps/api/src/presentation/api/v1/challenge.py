from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.presentation.schemas.challenge import ChallengeResponse

router = APIRouter(prefix="/challenge", tags=["Challenge"])


class ChallengeGenerateRequest(BaseModel):
    track: str = Field(
        ...,
        description="Trilha do desafio: Data Engineer, Full Stack Engineer, AI Engineer",
    )


@router.post("/generate", response_model=ChallengeResponse, status_code=status.HTTP_201_CREATED)
async def generate_challenge(payload: ChallengeGenerateRequest) -> ChallengeResponse:
    """Gera um novo desafio técnico utilizando o Gemini e persiste."""
    try:
        ai_service = GeminiChallengeService()
        generated = await ai_service.generate_challenge(track=payload.track)

        return ChallengeResponse(
            id="mock-challenge-id",
            track=payload.track,
            seed=generated.seed,
            scenario=generated.scenario,
            dataset=generated.dataset,
            created_at=datetime.now(UTC),
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate challenge: {e!s}",
        ) from e
