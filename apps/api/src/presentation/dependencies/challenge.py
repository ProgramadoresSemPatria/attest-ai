from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from src.application.ports.auth import AttemptCounter
from src.application.ports.challenge import ChallengeGenerator, SubmissionEvaluator
from src.application.ports.execution import CodeExecutor, SqlExecutor
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_limits import (
    ASSESSMENT_WINDOW,
    ASSESSMENTS_PER_IP_PER_HOUR,
    EXECUTION_WINDOW,
    EXECUTIONS_PER_ASSESSMENT,
)
from src.presentation.dependencies.auth import client_ip


def get_challenge_generator(request: Request) -> ChallengeGenerator:
    generator: ChallengeGenerator | None = request.app.state.challenge_generator
    if generator is None:  # no GEMINI_API_KEY: refuse instead of calling with another key
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return generator


def get_submission_evaluator(request: Request) -> SubmissionEvaluator:
    evaluator: SubmissionEvaluator | None = request.app.state.submission_evaluator
    if evaluator is None:  # no GEMINI_API_KEY: refuse instead of inventing a score
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return evaluator


async def admit_new_assessment(request: Request) -> None:
    """BR-010: at most 20 assessments per IP per hour; when the count cannot be checked, refuse."""
    attempts: AttemptCounter | None = request.app.state.attempts
    if attempts is None:  # no Redis: fail closed instead of an unlimited route
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    started = await attempts.increment(f"assessment_start:ip:{client_ip(request)}", ASSESSMENT_WINDOW)
    if started > ASSESSMENTS_PER_IP_PER_HOUR:
        raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)


async def admit_part_execution(request: Request, assessment_id: UUID) -> None:
    """BR-010: at most 30 executions per assessment; fail closed without Redis."""
    attempts: AttemptCounter | None = request.app.state.attempts
    if attempts is None:
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    runs = await attempts.increment(f"assessment_execute:{assessment_id}", EXECUTION_WINDOW)
    if runs > EXECUTIONS_PER_ASSESSMENT:
        raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)


def get_sql_executor(request: Request) -> SqlExecutor:
    executor: SqlExecutor = request.app.state.sql_executor
    return executor


def get_code_executor(request: Request) -> CodeExecutor | None:
    executor: CodeExecutor | None = request.app.state.code_executor
    return executor


ChallengeGeneratorDep = Annotated[ChallengeGenerator, Depends(get_challenge_generator)]
SubmissionEvaluatorDep = Annotated[SubmissionEvaluator, Depends(get_submission_evaluator)]
SqlExecutorDep = Annotated[SqlExecutor, Depends(get_sql_executor)]
CodeExecutorDep = Annotated[CodeExecutor | None, Depends(get_code_executor)]
