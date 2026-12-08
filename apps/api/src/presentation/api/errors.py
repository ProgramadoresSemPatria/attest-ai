from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.domain.exceptions.errors import AppError, ErrorCode

_STATUS = {
    ErrorCode.INVALID_CREDENTIALS: status.HTTP_401_UNAUTHORIZED,
    ErrorCode.UNAUTHENTICATED: status.HTTP_401_UNAUTHORIZED,
    ErrorCode.EMAIL_NOT_VERIFIED: status.HTTP_403_FORBIDDEN,
    ErrorCode.INVALID_CODE: status.HTTP_400_BAD_REQUEST,
    ErrorCode.WEAK_PASSWORD: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ErrorCode.TOO_MANY_ATTEMPTS: status.HTTP_429_TOO_MANY_REQUESTS,
    ErrorCode.SERVICE_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
}

_MESSAGE = {
    ErrorCode.INVALID_CREDENTIALS: "Incorrect e-mail or password.",
    ErrorCode.UNAUTHENTICATED: "Log in to continue.",
    ErrorCode.EMAIL_NOT_VERIFIED: "Confirm your e-mail with the code we sent before logging in.",
    ErrorCode.INVALID_CODE: "Invalid or expired code.",
    ErrorCode.WEAK_PASSWORD: (
        "The password needs 8 to 72 bytes, with an uppercase letter, a lowercase letter, "
        "a digit and a special character."
    ),
    ErrorCode.TOO_MANY_ATTEMPTS: "Too many attempts, please wait and try again.",
    ErrorCode.SERVICE_UNAVAILABLE: "Service temporarily unavailable, try again shortly.",
}


def error_body(code: str, message: str, **extra: object) -> dict[str, object]:
    return {"error": {"code": code, "message": message, **extra}}


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        raise exc
    return JSONResponse(status_code=_STATUS[exc.code], content=error_body(exc.code, _MESSAGE[exc.code]))


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        raise exc
    # Only the field paths: FastAPI's default echoes the input, which may be a password.
    fields = sorted({".".join(str(p) for p in err["loc"][1:]) for err in exc.errors()})
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=error_body("VALIDATION_ERROR", "Some fields are invalid.", fields=fields),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
