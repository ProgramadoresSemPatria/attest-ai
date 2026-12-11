from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from src.domain.value_objects.track import Track
from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.dependencies.auth import get_current_account
from src.presentation.dependencies.challenge import ChallengeGeneratorDep, admit_new_assessment
from src.presentation.schemas.challenge import ChallengeResponse

router = APIRouter(prefix="/challenge", tags=["Challenge"])


class ChallengeGenerateRequest(BaseModel):
    track: Track = Field(..., description="Challenge track (BR-001)")


@router.post(
    "/generate",
    response_model=ChallengeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_account)],
)
async def generate_challenge(
    payload: ChallengeGenerateRequest, request: Request, generator: ChallengeGeneratorDep
) -> ChallengeResponse:
    """Generate a technical challenge with Gemini for a logged-in candidate.

    The BR-010 limit is counted only after login, the AI check and body validation pass, so a refused request
    never spends one of the IP's assessments. Any failure reaches the shared error body, never its detail.
    The AI work gets `SYNC_AI_ROUTE_SECONDS`, so a 503 still arrives before the BFF's 10 s limit.
    """
    await admit_new_assessment(request)
    with route_ai_operation():
        generated = await generator.generate_challenge(track=payload.track)
    return ChallengeResponse(
        id="mock-challenge-id",
        track=payload.track,
        seed=generated.seed,
        scenario=generated.scenario,
        dataset=generated.dataset,
        created_at=datetime.now(UTC),
    )
