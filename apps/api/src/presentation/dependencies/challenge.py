from typing import Annotated

from fastapi import Depends, Request

from src.application.ports.auth import AttemptCounter
from src.application.ports.challenge import ChallengeGenerator, SqlRunner, SubmissionEvaluator
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_limits import ASSESSMENT_WINDOW, ASSESSMENTS_PER_IP_PER_HOUR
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


def get_sql_runner(request: Request) -> SqlRunner:
    runner: SqlRunner = request.app.state.sql_runner
    return runner


async def admit_new_assessment(request: Request) -> None:
    """BR-010: at most 20 assessments per IP per hour; when the count cannot be checked, refuse."""
    attempts: AttemptCounter | None = request.app.state.attempts
    if attempts is None:  # no Redis: fail closed instead of an unlimited route
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    started = await attempts.increment(f"assessment_start:ip:{client_ip(request)}", ASSESSMENT_WINDOW)
    if started > ASSESSMENTS_PER_IP_PER_HOUR:
        raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)


ChallengeGeneratorDep = Annotated[ChallengeGenerator, Depends(get_challenge_generator)]
SubmissionEvaluatorDep = Annotated[SubmissionEvaluator, Depends(get_submission_evaluator)]
SqlRunnerDep = Annotated[SqlRunner, Depends(get_sql_runner)]
