import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.domain.exceptions.errors import ERROR_CATALOG, AppError, ErrorCode

_logger = logging.getLogger(__name__)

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


def error_body(code: ErrorCode, /, **extra: object) -> dict[str, object]:
    return {"error": {"code": code.value, "message": ERROR_CATALOG[code].message, **extra}}


def error_response(code: ErrorCode, **extra: object) -> JSONResponse:
    return JSONResponse(status_code=ERROR_CATALOG[code].status, content=error_body(code, **extra))


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return error_response(exc.code)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    # Only the field paths: FastAPI's default echoes the input, which may be a password.
    fields = sorted({".".join(str(p) for p in err["loc"][1:]) for err in exc.errors()})
    return error_response(ErrorCode.VALIDATION_ERROR, fields=fields)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code),
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    # Method and path only: the body, headers, cookies and query may hold a password, token or e-mail.
    _logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return error_response(ErrorCode.INTERNAL_ERROR)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled_error)
