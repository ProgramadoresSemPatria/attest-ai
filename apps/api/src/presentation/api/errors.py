from typing import Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from src.application.ports.ai import AiUnavailable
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
    return with_request_headers(request.scope, error_response(exc.code, **exc.details))


async def _ai_unavailable(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AiUnavailable):
        raise exc
    # Fail closed (ADR 0001): no provider gave a valid answer, so nothing is generated or graded now.
    return with_request_headers(request.scope, error_response(ErrorCode.SERVICE_UNAVAILABLE))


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
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    # Any other exception: `presentation.middleware.unhandled_errors`, which logs it sanitized. An `Exception`
    # handler here would run inside Starlette's `ServerErrorMiddleware`, which re-raises to the server.
