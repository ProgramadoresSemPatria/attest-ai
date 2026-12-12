from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from typing import NamedTuple


class ErrorCode(StrEnum):
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CODE = "INVALID_CODE"
    WEAK_PASSWORD = "WEAK_PASSWORD"  # noqa: S105 (an error code, not a password)
    TOO_MANY_ATTEMPTS = "TOO_MANY_ATTEMPTS"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    FORBIDDEN_ORIGIN = "FORBIDDEN_ORIGIN"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    PROVIDER_DISABLED = "PROVIDER_DISABLED"
    PROVIDER_EMAIL_NOT_VERIFIED = "PROVIDER_EMAIL_NOT_VERIFIED"
    PROVIDER_ALREADY_LINKED = "PROVIDER_ALREADY_LINKED"
    PROVIDER_LOGIN_FAILED = "PROVIDER_LOGIN_FAILED"
    CHALLENGE_TRACK_UNAVAILABLE = "CHALLENGE_TRACK_UNAVAILABLE"
    ASSESSMENT_IN_PROGRESS = "ASSESSMENT_IN_PROGRESS"
    ASSESSMENT_WAITING_PERIOD = "ASSESSMENT_WAITING_PERIOD"
    ASSESSMENT_FINISHED = "ASSESSMENT_FINISHED"


class ErrorInfo(NamedTuple):
    status: HTTPStatus
    message: str


# The single catalog: every code the API can answer, with its HTTP status and message.
ERROR_CATALOG: dict[ErrorCode, ErrorInfo] = {
    ErrorCode.INVALID_CREDENTIALS: ErrorInfo(HTTPStatus.UNAUTHORIZED, "Incorrect e-mail or password."),
    ErrorCode.UNAUTHENTICATED: ErrorInfo(HTTPStatus.UNAUTHORIZED, "Log in to continue."),
    ErrorCode.EMAIL_NOT_VERIFIED: ErrorInfo(
        HTTPStatus.FORBIDDEN, "Confirm your e-mail with the code we sent before logging in."
    ),
    ErrorCode.INVALID_CODE: ErrorInfo(HTTPStatus.BAD_REQUEST, "Invalid or expired code."),
    ErrorCode.WEAK_PASSWORD: ErrorInfo(
        HTTPStatus.UNPROCESSABLE_CONTENT,
        "The password needs 8 to 72 bytes, with an uppercase letter, a lowercase letter, "
        "a digit and a special character.",
    ),
    ErrorCode.TOO_MANY_ATTEMPTS: ErrorInfo(
        HTTPStatus.TOO_MANY_REQUESTS, "Too many attempts, please wait and try again."
    ),
    ErrorCode.SERVICE_UNAVAILABLE: ErrorInfo(
        HTTPStatus.SERVICE_UNAVAILABLE, "Service temporarily unavailable, try again shortly."
    ),
    ErrorCode.VALIDATION_ERROR: ErrorInfo(HTTPStatus.UNPROCESSABLE_CONTENT, "Some fields are invalid."),
    ErrorCode.FORBIDDEN_ORIGIN: ErrorInfo(HTTPStatus.FORBIDDEN, "Request refused."),
    ErrorCode.NOT_FOUND: ErrorInfo(HTTPStatus.NOT_FOUND, "Not found."),
    ErrorCode.METHOD_NOT_ALLOWED: ErrorInfo(HTTPStatus.METHOD_NOT_ALLOWED, "Method not allowed."),
    ErrorCode.INTERNAL_ERROR: ErrorInfo(
        HTTPStatus.INTERNAL_SERVER_ERROR, "Something went wrong, try again shortly."
    ),
    ErrorCode.PROVIDER_DISABLED: ErrorInfo(HTTPStatus.NOT_FOUND, "This login option is not available."),
    ErrorCode.PROVIDER_EMAIL_NOT_VERIFIED: ErrorInfo(
        HTTPStatus.FORBIDDEN, "Your e-mail at this provider is not verified. Verify it there and try again."
    ),
    ErrorCode.PROVIDER_ALREADY_LINKED: ErrorInfo(
        HTTPStatus.CONFLICT, "This provider account is already linked to another account."
    ),
    ErrorCode.PROVIDER_LOGIN_FAILED: ErrorInfo(
        HTTPStatus.BAD_REQUEST, "Login with the provider did not complete, please try again."
    ),
    ErrorCode.CHALLENGE_TRACK_UNAVAILABLE: ErrorInfo(
        HTTPStatus.UNPROCESSABLE_CONTENT, "This track has no challenge available yet."
    ),
    ErrorCode.ASSESSMENT_IN_PROGRESS: ErrorInfo(
        HTTPStatus.CONFLICT, "You already have an assessment in progress."
    ),
    ErrorCode.ASSESSMENT_WAITING_PERIOD: ErrorInfo(
        HTTPStatus.CONFLICT, "This track is not open for a new assessment yet."
    ),
    ErrorCode.ASSESSMENT_FINISHED: ErrorInfo(HTTPStatus.CONFLICT, "This assessment has already ended."),
}

_missing = set(ErrorCode) - set(ERROR_CATALOG)
if _missing:
    raise RuntimeError(f"ErrorCode without a catalog entry: {sorted(_missing)}")


class AppError(Exception):
    """An expected failure with a stable code; the presentation layer maps it to an HTTP status.

    `details` go to the client beside the code (which assessment, which date): never internal detail.
    """

    def __init__(self, code: ErrorCode, details: Mapping[str, str] | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.details: Mapping[str, str] = details or {}
