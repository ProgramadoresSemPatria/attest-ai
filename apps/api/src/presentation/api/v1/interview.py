"""The Socratic interview (BR-006): answer the open question, or resume when a question is missing.

Each answer is stored once per question; sending the same answer again resumes, another one is refused. The
number of questions is fixed by the answered parts; a further answer gets `INTERVIEW_OVER`. When no AI
answers in time, the next question is a prepared one, so the interview never waits on a provider. After the
last answer the grade is tried; without an AI the assessment is pending (BR-018).
"""

from fastapi import APIRouter, Depends

from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.dependencies.assessment import AssessmentsDep, private_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.schemas.assessment import (
    AssessmentRequest,
    InterviewStepResponse,
    RespondRequest,
    step_response,
)

router = APIRouter(prefix="/interview", tags=["Interview"], dependencies=[Depends(private_no_store)])


@router.post("/respond")
async def respond(
    payload: RespondRequest, account: CurrentAccountDep, assessments: AssessmentsDep
) -> InterviewStepResponse:
    with route_ai_operation():
        assessment, question = await assessments.respond(
            account.id, payload.assessment_id, payload.turn, payload.answer
        )
    return step_response(assessment, question)


@router.post("/question")
async def question(
    payload: AssessmentRequest, account: CurrentAccountDep, assessments: AssessmentsDep
) -> InterviewStepResponse:
    with route_ai_operation():
        assessment, open_question = await assessments.advance(account.id, payload.assessment_id)
    return step_response(assessment, open_question)
