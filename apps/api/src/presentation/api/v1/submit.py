from fastapi import APIRouter, HTTPException, status

from src.infrastructure.ai.gemini_evaluator import GeminiEvaluatorService
from src.infrastructure.execution.sandbox import SandboxService
from src.presentation.schemas.attempt import ChallengeSubmitRequest, ChallengeSubmitResponse

router = APIRouter(prefix="/challenge", tags=["Challenge"])


@router.post("/submit", response_model=ChallengeSubmitResponse, status_code=status.HTTP_201_CREATED)
async def submit_challenge(payload: ChallengeSubmitRequest) -> ChallengeSubmitResponse:
    """Submete a solução de código para o desafio."""
    try:
        sandbox_res = SandboxService.execute_sql_challenge(
            dataset_payload="id,value\n1,100", solution_code=payload.solution_code
        )

        evaluator = GeminiEvaluatorService()
        evaluation = await evaluator.evaluate_submission(
            scenario="Sample technical scenario",
            solution_code=payload.solution_code,
            paste_count=payload.telemetry.paste_count,
            tab_switches=payload.telemetry.tab_switches,
            time_spent_seconds=payload.telemetry.time_spent_seconds,
            sandbox_success=sandbox_res["success"],
            sandbox_error=sandbox_res["error"],
        )

        return ChallengeSubmitResponse(
            attempt_id="mock-attempt-id",
            technical_score=evaluation.technical_score,
            initial_question=evaluation.initial_question,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to submit challenge: {e!s}",
        ) from e
