"""The Socratic interview (BR-006): answer the open question, or resume when a question is missing.

Each answer is stored once per question; sending the same answer again resumes, another one is refused. The
interview ends after the 3rd answer, or the 2nd when the AI has nothing more to ask; a further answer gets
`INTERVIEW_OVER`. When no provider answers, the answer stays stored, the call answers 503 and
`POST /interview/question` (or the same answer again) asks the next question. Every answer is `no-store`.
"""

from fastapi import APIRouter, Depends

from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.api.v1.assessment import step_out
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.challenge import AssessmentLifecycleDep, no_store
from src.presentation.schemas.assessment import AssessmentRequest, InterviewStepOut, RespondRequest

router = APIRouter(prefix="/interview", tags=["Interview"], dependencies=[Depends(no_store)])


@router.post("/respond", response_model=InterviewStepOut)
async def respond(
    payload: RespondRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> InterviewStepOut:
    with route_ai_operation():
        record, question = await lifecycle.respond(
            account.id, payload.assessment_id, payload.turn, payload.answer
        )
    return step_out(record, question)


@router.post("/question", response_model=InterviewStepOut)
async def question(
    payload: AssessmentRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> InterviewStepOut:
    with route_ai_operation():
        record, open_question = await lifecycle.question(account.id, payload.assessment_id)
    return step_out(record, open_question)
