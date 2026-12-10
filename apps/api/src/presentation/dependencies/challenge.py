from typing import Annotated

from fastapi import Depends, Request

from src.application.ports.challenge import ChallengeGenerator, SqlRunner, SubmissionEvaluator
from src.domain.exceptions.errors import AppError, ErrorCode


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


ChallengeGeneratorDep = Annotated[ChallengeGenerator, Depends(get_challenge_generator)]
SubmissionEvaluatorDep = Annotated[SubmissionEvaluator, Depends(get_submission_evaluator)]
SqlRunnerDep = Annotated[SqlRunner, Depends(get_sql_runner)]
