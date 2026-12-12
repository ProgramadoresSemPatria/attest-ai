from typing import Annotated

from fastapi import Depends, Request, Response

from src.application.ports.auth import AttemptCounter
from src.application.use_cases.assessment_lifecycle import AssessmentLifecycle
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_limits import ASSESSMENT_WINDOW, ASSESSMENTS_PER_IP_PER_HOUR
from src.presentation.api.errors import mark_no_store
from src.presentation.dependencies.auth import client_ip


def get_assessment_lifecycle(request: Request) -> AssessmentLifecycle:
    lifecycle: AssessmentLifecycle | None = request.app.state.assessment_lifecycle
    if lifecycle is None:  # no database, Redis or AI provider: refuse instead of guessing any step
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return lifecycle


async def admit_new_assessment(request: Request) -> None:
    """BR-010: at most 20 assessments per IP per hour; when the count cannot be checked, refuse."""
    attempts: AttemptCounter | None = request.app.state.attempts
    if attempts is None:  # no Redis: fail closed instead of an unlimited route
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    started = await attempts.increment(f"assessment_start:ip:{client_ip(request)}", ASSESSMENT_WINDOW)
    if started > ASSESSMENTS_PER_IP_PER_HOUR:
        raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)


def no_store(request: Request, response: Response) -> None:
    """Every assessment answer is the candidate's own: never stored by a browser, proxy or CDN, errors too."""
    response.headers["Cache-Control"] = "no-store"
    mark_no_store(request.scope)


AssessmentLifecycleDep = Annotated[AssessmentLifecycle, Depends(get_assessment_lifecycle)]
