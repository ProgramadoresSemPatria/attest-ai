from functools import partial

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from src.domain.value_objects.track import Track
from src.presentation.dependencies.assessment import AssessmentsDep, private_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.challenge import ChallengeGeneratorDep, admit_new_assessment
from src.presentation.schemas.assessment import AssessmentResponse, assessment_response

router = APIRouter(prefix="/challenge", tags=["Challenge"], dependencies=[Depends(private_no_store)])


class ChallengeGenerateRequest(BaseModel):
    track: Track = Field(..., description="Challenge track (BR-001)")


@router.post("/generate", status_code=status.HTTP_201_CREATED)
async def generate_challenge(
    payload: ChallengeGenerateRequest,
    request: Request,
    account: CurrentAccountDep,
    generator: ChallengeGeneratorDep,
    assessments: AssessmentsDep,
) -> AssessmentResponse:
    """Start an assessment: generate the whole challenge of a track in one validated AI call and store it.

    Refused before any AI call, and before the BR-010 limit is counted: a track whose code cannot run yet, a
    second assessment in progress (409, naming it) and the same track before the BR-014 wait (409, with the
    date it opens). The answer carries only what the candidate sees: the answer key stays on the server
    (BR-002). Any failure reaches the shared error body, never its detail.
    """
    assessment = await assessments.start(
        account.id, payload.track, generator=generator, admit=partial(admit_new_assessment, request)
    )
    return assessment_response(assessment)
