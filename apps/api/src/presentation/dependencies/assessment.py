from typing import Annotated

from fastapi import Depends, Request, Response

from src.application.use_cases.assessments import AssessmentUseCases
from src.domain.exceptions.errors import AppError, ErrorCode
from src.presentation.api.errors import mark_no_store


def private_no_store(request: Request, response: Response) -> None:
    """One candidate's data: no cache keeps it, errors included."""
    mark_no_store(request.scope)
    response.headers["Cache-Control"] = "private, no-store"


def get_assessments(request: Request) -> AssessmentUseCases:
    assessments: AssessmentUseCases | None = request.app.state.assessments
    if assessments is None:  # no database configured: refuse instead of starting one nobody stored
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return assessments


AssessmentsDep = Annotated[AssessmentUseCases, Depends(get_assessments)]
