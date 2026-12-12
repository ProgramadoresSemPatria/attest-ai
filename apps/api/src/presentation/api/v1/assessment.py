"""The candidate's own assessments (BR-007, BR-014, BR-015, BR-017, BR-018); `POST /challenge/generate`
starts one.

The account comes from the session only: another account's assessment answers the same 404 as an unknown one.
Every answer is `private, no-store`. Reading a pending assessment tries its grade again (BR-018), within the
route's AI deadline; it answers the assessment as stored either way.
"""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.dependencies.assessment import AssessmentsDep, private_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.schemas.assessment import (
    AccountAssessmentsResponse,
    AssessmentResponse,
    FeedbackResponse,
    ReportResponse,
    account_assessments_response,
    assessment_response,
    feedback_response,
    report_response,
)

router = APIRouter(prefix="/assessment", tags=["Assessment"], dependencies=[Depends(private_no_store)])


@router.get("")
async def list_assessments(
    account: CurrentAccountDep, assessments: AssessmentsDep
) -> AccountAssessmentsResponse:
    """The account's own assessments and each track's availability, for the dashboard (BR-001, BR-014)."""
    return account_assessments_response(await assessments.overview(account.id))


@router.get("/{assessment_id}")
async def get_assessment(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> AssessmentResponse:
    """The assessment with its challenge, the end of its time as the server counts it, and every stored step.
    A pending one is graded first when an AI answers now."""
    with route_ai_operation():
        assessment = await assessments.get(account.id, assessment_id)
    return assessment_response(assessment)


@router.post("/{assessment_id}/abandon")
async def abandon_assessment(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> AssessmentResponse:
    """End the assessment as not passed; the BR-014 wait starts now. 409 when it ended in another way."""
    return assessment_response(await assessments.abandon(account.id, assessment_id))


@router.post("/{assessment_id}/report")
async def get_report(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> ReportResponse:
    """The stored grade (BR-007). A pending assessment is graded now; 503 while no AI can (BR-018)."""
    with route_ai_operation():
        report = await assessments.report(account.id, assessment_id)
    return report_response(report)


@router.post("/{assessment_id}/feedback")
async def get_feedback(
    assessment_id: UUID, account: CurrentAccountDep, assessments: AssessmentsDep
) -> FeedbackResponse:
    """The private feedback, written once after the grade (BR-015); 503 while no AI answers."""
    with route_ai_operation():
        feedback = await assessments.feedback(account.id, assessment_id)
    return feedback_response(feedback)
