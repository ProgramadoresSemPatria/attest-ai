from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.challenge_shape import generates_challenge
from src.domain.value_objects.track import Track
from src.presentation.dependencies.auth import get_current_account
from src.presentation.dependencies.challenge import ChallengeGeneratorDep, admit_new_assessment
from src.presentation.schemas.challenge import ChallengeResponse, challenge_response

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
    """Generate the whole challenge of a track in one validated AI call, for a logged-in candidate.

    A track with no challenge yet (AI Engineer) is refused first, and the BR-010 limit is counted only after
    login, the AI check, body validation and the track pass, so a refused request never spends one of the
    IP's assessments. The answer carries only what the candidate sees: the answer key stays on the server
    (BR-002). Any failure reaches the shared error body, never its detail.
    """
    if not generates_challenge(payload.track):
        raise AppError(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)
    await admit_new_assessment(request)
    generated = await generator.generate_challenge(track=payload.track)
    return challenge_response(generated, challenge_id="mock-challenge-id", created_at=datetime.now(UTC))
