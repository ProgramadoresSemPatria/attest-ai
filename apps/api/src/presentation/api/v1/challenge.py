from functools import partial
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from src.domain.value_objects.track import Track
from src.presentation.dependencies.assessment import AssessmentsDep, private_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.challenge import (
    ChallengeGeneratorDep,
    CodeExecutorDep,
    SqlExecutorDep,
    admit_new_assessment,
    admit_part_execution,
)
from src.presentation.schemas.assessment import AssessmentResponse, assessment_response
from src.presentation.schemas.challenge import ChallengeExecuteResponse, challenge_execute_response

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
    """Start an assessment: get the whole challenge of a track, from the AI or from Blueprints, and store it.

    Refused before any AI call, and before the BR-010 limit is counted: a track whose code cannot run yet, a
    second assessment in progress (409, naming it) and the same track before the BR-014 wait (409, with the
    date it opens). The answer carries only what the candidate sees: the answer key stays on the server
    (BR-002). Any failure reaches the shared error body, never its detail.
    """
    assessment = await assessments.start(
        account.id, payload.track, generator=generator, admit=partial(admit_new_assessment, request)
    )
    return assessment_response(assessment)


class ChallengeExecuteRequest(BaseModel):
    assessment_id: UUID
    part: int = Field(..., ge=1, le=3)
    code: str = Field(..., max_length=300_000)


@router.post("/execute")
async def execute_challenge_part(
    payload: ChallengeExecuteRequest,
    request: Request,
    account: CurrentAccountDep,
    assessments: AssessmentsDep,
    sql_executor: SqlExecutorDep,
    code_executor: CodeExecutorDep,
) -> ChallengeExecuteResponse:
    """Run one part's code on the visible data or tests only, without submitting (BR-019)."""
    run = await assessments.execute(
        account.id,
        payload.assessment_id,
        payload.part,
        payload.code,
        sql=sql_executor,
        sandbox=code_executor,
        admit=partial(admit_part_execution, request, payload.assessment_id),
    )
    return challenge_execute_response(run)
