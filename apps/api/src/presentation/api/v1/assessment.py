"""The candidate's own assessments (BR-014, BR-017); `POST /challenge/generate` starts one.

The account comes from the session only: another account's assessment answers the same 404 as an unknown one.
"""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.presentation.dependencies.assessment import AssessmentsDep, private_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.schemas.assessment import AssessmentResponse, assessment_response

router = APIRouter(prefix="/assessment", tags=["Assessment"], dependencies=[Depends(private_no_store)])


@router.get("/{assessment_id}")
async def get_assessment(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> AssessmentResponse:
    """The assessment with its challenge and the end of its time, as the server counts it."""
    return assessment_response(await assessments.get(account.id, assessment_id))


@router.post("/{assessment_id}/abandon")
async def abandon_assessment(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> AssessmentResponse:
    """End the assessment as not passed; the BR-014 wait starts now. 409 when it ended in another way."""
    return assessment_response(await assessments.abandon(account.id, assessment_id))
