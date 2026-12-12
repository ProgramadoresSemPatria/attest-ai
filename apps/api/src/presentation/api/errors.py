from typing import Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from src.application.ports.ai import AiUnavailable
from src.application.ports.challenge import ExecutorBusy
from src.domain.exceptions.assessment import (
    AssessmentInProgress,
    AssessmentNotFound,
    AssessmentRefused,
    AssessmentStepConflict,
    InterviewOver,
    TrackUnavailable,
    TrackWaitingPeriod,
)
from src.domain.exceptions.errors import ERROR_CATALOG, AppError, ErrorCode

# Starlette/FastAPI raise HTTPException with bare statuses (404, 405, 401 from security helpers).
# The original status is always kept; the code is the closest catalog entry.
_STATUS_TO_CODE = {
    400: ErrorCode.VALIDATION_ERROR,
    401: ErrorCode.UNAUTHENTICATED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    429: ErrorCode.TOO_MANY_ATTEMPTS,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


# Set in a request's ASGI scope by a route whose every answer must stay out of caches, errors included.
_NO_STORE: Final = "attest.no_store"


def mark_no_store(scope: Scope) -> None:
    """Opt this request in: its error answers (a 4xx here, a 503, the crash 500) get `no-store` too.

    Per request, not global: routes that do not opt in answer exactly as before.
    """
    scope[_NO_STORE] = True


def with_request_headers[R: Response](scope: Scope, response: R) -> R:
    if scope.get(_NO_STORE) is True:
        response.headers["Cache-Control"] = "no-store"
    return response


def error_body(code: ErrorCode, /, **extra: object) -> dict[str, object]:
    return {"error": {"code": code.value, "message": ERROR_CATALOG[code].message, **extra}}


def error_response(code: ErrorCode, **extra: object) -> JSONResponse:
    return JSONResponse(status_code=ERROR_CATALOG[code].status, content=error_body(code, **extra))


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return with_request_headers(request.scope, error_response(exc.code))


async def _ai_unavailable(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AiUnavailable):
        raise exc
    # Fail closed (ADR 0001): no provider gave a valid answer, so nothing is generated or graded now.
    return with_request_headers(request.scope, error_response(ErrorCode.SERVICE_UNAVAILABLE))


async def _executor_busy(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ExecutorBusy):
        raise exc
    # ADR 0002: every execution slot is taken; refuse with a retryable error instead of queueing.
    return with_request_headers(request.scope, error_response(ErrorCode.SERVICE_UNAVAILABLE))


def assessment_refusal_response(exc: AssessmentRefused) -> JSONResponse:
    """Each refusal with only what the candidate can act on (BR-006, BR-014): never a score or an answer."""
    match exc:
        case AssessmentNotFound():
            return error_response(ErrorCode.NOT_FOUND)
        case AssessmentInProgress(assessment_id=assessment_id):
            return error_response(ErrorCode.ASSESSMENT_IN_PROGRESS, assessmentId=str(assessment_id))
        case TrackWaitingPeriod(opens_at=opens_at):
            return error_response(ErrorCode.TRACK_WAITING_PERIOD, opensAt=opens_at.isoformat())
        case TrackUnavailable():
            return error_response(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)
        case InterviewOver():
            return error_response(ErrorCode.INTERVIEW_OVER)
        case AssessmentStepConflict(conflict=conflict):
            return error_response(ErrorCode.ASSESSMENT_STEP_CONFLICT, reason=conflict.value)
    return error_response(ErrorCode.INTERNAL_ERROR)


async def _assessment_refused(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AssessmentRefused):
        raise exc
    return with_request_headers(request.scope, assessment_refusal_response(exc))


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    # Only the field paths: FastAPI's default echoes the input, which may be a password.
    fields = sorted({".".join(str(p) for p in err["loc"][1:]) for err in exc.errors()})
    return with_request_headers(request.scope, error_response(ErrorCode.VALIDATION_ERROR, fields=fields))


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    response = JSONResponse(
        status_code=exc.status_code,
        content=error_body(code),
        headers=dict(exc.headers) if exc.headers else None,
    )
    return with_request_headers(request.scope, response)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(AiUnavailable, _ai_unavailable)
    app.add_exception_handler(ExecutorBusy, _executor_busy)
    app.add_exception_handler(AssessmentRefused, _assessment_refused)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    # Any other exception: `presentation.middleware.unhandled_errors`, which logs it sanitized. An `Exception`
    # handler here would run inside Starlette's `ServerErrorMiddleware`, which re-raises to the server.
