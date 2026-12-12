"""Start an assessment with a new challenge, and submit its solution (BR-001 to BR-005, BR-010, BR-014).

Both answer within the route's AI deadline (`route_ai_operation`), which also bounds the execution, so a 503
still reaches the BFF before its 10 s limit. Every answer is `no-store`.
"""

from fastapi import APIRouter, Depends, status
from fastapi.requests import Request
from pydantic import JsonValue, ValidationError

from src.application.dto.evaluation import TelemetryEvidence
from src.presentation.api.ai_deadline import route_ai_operation
from src.presentation.api.v1.assessment import assessment_out, step_out
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.challenge import AssessmentLifecycleDep, admit_new_assessment, no_store
from src.presentation.schemas.assessment import (
    AssessmentOut,
    InterviewStepOut,
    StartAssessmentRequest,
    SubmitRequest,
    TelemetryIn,
)

router = APIRouter(prefix="/challenge", tags=["Challenge"], dependencies=[Depends(no_store)])


@router.post("/generate", response_model=AssessmentOut, status_code=status.HTTP_201_CREATED)
async def generate_challenge(
    payload: StartAssessmentRequest,
    request: Request,
    account: CurrentAccountDep,
    lifecycle: AssessmentLifecycleDep,
) -> AssessmentOut:
    """Start an assessment for the logged-in candidate with a new challenge (BR-002).

    The track is checked first (only Data Engineer runs until the D-01 sandbox exists: the others answer
    `CHALLENGE_TRACK_UNAVAILABLE`), then BR-014 (one in progress, the track's waiting period), then the
    BR-010 limit is counted, so a refused start spends neither the IP's assessments nor an AI call. The
    answer key stays on the server.
    """
    await lifecycle.check_can_start(account.id, payload.track)
    await admit_new_assessment(request)
    with route_ai_operation():
        record = await lifecycle.start(account.id, payload.track)
    return assessment_out(record)


@router.post("/submit", response_model=InterviewStepOut)
async def submit_solution(
    payload: SubmitRequest, account: CurrentAccountDep, lifecycle: AssessmentLifecycleDep
) -> InterviewStepOut:
    """Run the solution in the isolated executor and answer with the server's result and the first question.

    `solutions` holds one query per part, in the challenge's order. Any result the browser sends is ignored:
    only the code and the telemetry are read (BR-004). Sending the
    same solution again returns what is stored; when no AI provider answered, it asks the first question again
    (BR-006).
    """
    with route_ai_operation():
        record, question = await lifecycle.submit(
            account.id, payload.assessment_id, tuple(payload.solutions), _telemetry(payload.telemetry)
        )
    return step_out(record, question)


def _telemetry(raw: JsonValue) -> TelemetryEvidence | None:
    """BR-005: malformed telemetry is discarded and the assessment continues without it."""
    if raw is None:
        return None
    try:
        parsed = TelemetryIn.model_validate(raw)
    except ValidationError:
        return None
    return TelemetryEvidence(
        paste_count=parsed.paste_count,
        pasted_snippets=parsed.pasted_snippets,
        tab_switches=parsed.tab_switches,
        time_spent_seconds=parsed.time_spent_seconds,
    )
