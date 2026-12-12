"""An unhandled exception answers the standard 500 body and is logged without stored values (finding H2).

Before: the `Exception` handler logged the whole chain with `exc_info`, and Starlette then re-raised the
exception to the server, which logged it again. A database error's chain quotes stored values (PostgreSQL's
DETAIL), so both logs could hold a candidate name, a salt, a certificate hash or an e-mail. Now no exception
message is logged, this project's own included: only types, frames and allowlisted identifier attributes.

The middleware wraps every route, so the HTTP error contracts the other handlers give are pinned here too.
"""

import logging
from collections.abc import AsyncIterator
from enum import StrEnum

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import Message, Receive, Scope, Send

from src.domain.exceptions.certificate import CertificateStorageError, InvalidCertificateRecord, RecordRule
from src.domain.exceptions.errors import AppError, ErrorCode
from src.main import create_app
from src.presentation.middleware.unhandled_errors import UnhandledErrors, describe_exception
from tests.conftest import FRONTEND_ORIGIN, make_settings

pytestmark = pytest.mark.anyio

SENTINEL = "Sentinel Qzx Name"
SENTINEL_EMAIL = "sentinel.qzx@example.invalid"
SENTINEL_HASH = "5e" * 32
SENTINEL_CODE = "482913"
INTERNAL = {"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong, try again shortly."}}


class _DriverError(Exception):
    """Like asyncpg's errors: the message quotes the row; identifiers are attributes."""

    sqlstate = "23514"
    constraint_name = "ck_certificates_technical_score"
    table_name = "certificates"
    detail = f"Failing row contains ({SENTINEL_HASH}, {SENTINEL})."


def _database_failure() -> None:
    try:
        raise _DriverError(f"violates check constraint; DETAIL: Failing row contains ({SENTINEL})")  # noqa: TRY301 (builds a chain on purpose)
    except _DriverError as driver:
        raise RuntimeError(f"(IntegrityError) {driver} [{SENTINEL_EMAIL}]") from driver


class _Body(BaseModel):
    email: str
    age: int


def _app() -> FastAPI:
    app = create_app(make_settings())

    @app.get("/boom/{certificate_hash}")
    async def boom(certificate_hash: str) -> None:
        _database_failure()

    @app.get("/own")
    async def own() -> None:
        try:
            _database_failure()
        except RuntimeError:
            raise CertificateStorageError(  # noqa: B904 (an implicit context is what is under test)
                "integrity", sqlstate="23514", constraint="ck_refused_by_test"
            )

    @app.post("/items")
    async def items(body: _Body) -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/http")
    async def http() -> None:
        raise HTTPException(status_code=401, detail=SENTINEL, headers={"WWW-Authenticate": "Bearer"})

    return app


@pytest.fixture
async def http() -> AsyncIterator[AsyncClient]:
    # `raise_app_exceptions` is on (httpx's default): an exception reaching the server fails the request.
    transport = ASGITransport(app=_app())
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def _app_logs(caplog: pytest.LogCaptureFixture) -> str:
    # Every record but the test client's own (httpx logs the URL it requested).
    records = [record for record in caplog.records if not record.name.startswith("httpx")]
    assert all(record.exc_info is None for record in records)
    return "".join(record.getMessage() + (record.exc_text or "") for record in records)


# --- 500: sanitized, answered, not re-raised ---------------------------------------------------------------


async def test_unhandled_error_answers_500_and_does_not_reach_the_server(
    http: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    response = await http.get(f"/boom/{SENTINEL_HASH}")
    assert response.status_code == 500
    assert response.json() == INTERNAL

    logged = _app_logs(caplog)
    # (Frames show source lines, so this file's own literals are not searched for, only the values.)
    for value in (SENTINEL, SENTINEL_EMAIL, SENTINEL_HASH, SENTINEL_HASH[:13]):
        assert value not in logged
    # What stays useful: the route template, every exception type in the chain, the frames, the identifiers.
    assert "GET /boom/{certificate_hash}" in logged
    assert "_DriverError" in logged
    assert "RuntimeError" in logged
    assert "_database_failure" in logged
    assert "sqlstate=23514" in logged
    assert "constraint_name=ck_certificates_technical_score" in logged
    assert "The above exception was the direct cause" in logged


async def test_own_exceptions_log_their_allowlisted_fields_never_their_message(
    http: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = await http.get("/own")
    assert response.status_code == 500
    logged = _app_logs(caplog)
    assert "CertificateStorageError (message not logged) [reason=integrity sqlstate=23514" in logged
    assert "constraint=ck_refused_by_test" in logged
    assert "certificate storage failed" not in logged  # its message, though written to be safe
    assert "builtins.RuntimeError (message not logged)" in logged
    assert logged.index("RuntimeError") < logged.index("CertificateStorageError")
    assert SENTINEL not in logged
    assert SENTINEL_EMAIL not in logged


class _Kind(StrEnum):
    BROKEN = "broken"


class _SrcError(Exception):
    """An exception of this project with a careless message and careless attributes."""


_SrcError.__module__ = "src.application.use_cases.issue"


def test_a_project_exception_message_is_never_logged() -> None:
    error = _SrcError(f"could not issue for {SENTINEL} <{SENTINEL_EMAIL}>")
    error.code = SENTINEL_CODE  # type: ignore[attr-defined]  # a plain string: could be an e-mail code
    error.rule = "candidate_name"  # type: ignore[attr-defined]  # not an enum member
    error.reason = SENTINEL  # type: ignore[attr-defined]  # not an identifier
    error.field = SENTINEL_EMAIL  # type: ignore[attr-defined]
    error.sqlstate = f"23505 {SENTINEL}"  # type: ignore[attr-defined]
    error.constraint_name = SENTINEL_HASH + "x"  # type: ignore[attr-defined]  # 129 characters
    shown = describe_exception(error)
    for value in (SENTINEL, SENTINEL_EMAIL, SENTINEL_CODE, SENTINEL_HASH[:13], "candidate_name", "could not"):
        assert value not in shown
    assert shown.rstrip().endswith("src.application.use_cases.issue._SrcError (message not logged)")


def test_enum_codes_and_record_rules_are_logged() -> None:
    assert "[code=NOT_FOUND]" in describe_exception(AppError(ErrorCode.NOT_FOUND))
    shown = describe_exception(InvalidCertificateRecord("candidate_name", RecordRule.NORMALIZATION))
    assert "[rule=normalization field=candidate_name]" in shown
    error = _SrcError()
    error.code = _Kind.BROKEN  # type: ignore[attr-defined]
    assert "[code=broken]" in describe_exception(error)


def test_describe_follows_python_order_and_links() -> None:
    try:
        _database_failure()
    except RuntimeError as error:
        shown = describe_exception(error)
    assert shown.index("_DriverError") < shown.index("RuntimeError")
    assert shown.count("Traceback (most recent call last):") == 2
    assert SENTINEL not in shown


def test_describe_survives_a_cycle_and_suppressed_context() -> None:
    first = ValueError(SENTINEL)
    second = KeyError(SENTINEL_EMAIL)
    first.__context__ = second
    second.__context__ = first
    shown = describe_exception(first)
    assert SENTINEL not in shown
    assert SENTINEL_EMAIL not in shown

    try:
        try:
            raise ValueError(SENTINEL)  # noqa: TRY301 (builds a chain on purpose)
        except ValueError:
            raise LookupError("hidden context") from None
    except LookupError as error:
        suppressed = describe_exception(error)
    assert "ValueError" not in suppressed


async def test_error_after_the_response_started_sends_no_second_response(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def streaming(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"first chunk", "more_body": True})
        raise RuntimeError(SENTINEL)

    sent: list[Message] = []

    async def record(message: Message) -> None:
        sent.append(message)

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    scope: Scope = {"type": "http", "method": "GET", "path": f"/stream/{SENTINEL_HASH}"}
    await UnhandledErrors(streaming)(scope, receive, record)  # does not raise to the server

    assert [message["type"] for message in sent] == ["http.response.start", "http.response.body"]
    assert sent[0]["status"] == 200
    logged = _app_logs(caplog)
    assert "Unhandled error on GET (unmatched route)" in logged
    assert SENTINEL not in logged
    assert SENTINEL_HASH not in logged


async def test_non_http_scopes_pass_through_untouched() -> None:
    seen: list[str] = []

    async def lifespan_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])
        raise RuntimeError("lifespan errors are the server's to report")

    async def receive() -> Message:
        return {"type": "lifespan.startup"}

    async def send(message: Message) -> None:
        return None

    with pytest.raises(RuntimeError):
        await UnhandledErrors(lifespan_app)({"type": "lifespan"}, receive, send)
    assert seen == ["lifespan"]


# --- Error contracts and middleware order, unchanged by the new middleware --------------------------------

SERVICE_UNAVAILABLE = {
    "error": {"code": "SERVICE_UNAVAILABLE", "message": "Service temporarily unavailable, try again shortly."}
}
CONTRACTS = [
    pytest.param(
        "GET", "/nowhere", {}, 404, {"error": {"code": "NOT_FOUND", "message": "Not found."}}, None, id="404"
    ),
    pytest.param(
        "POST",
        "/health",
        {},
        405,
        {"error": {"code": "METHOD_NOT_ALLOWED", "message": "Method not allowed."}},
        ("allow", "GET"),
        id="405",
    ),
    pytest.param(
        "POST",
        "/items",
        {"json": {"email": SENTINEL_EMAIL, "age": SENTINEL, "password": "hunter2"}},
        422,
        {"error": {"code": "VALIDATION_ERROR", "message": "Some fields are invalid.", "fields": ["age"]}},
        None,
        id="validation",
    ),
    pytest.param(
        "GET",
        "/http",
        {},
        401,
        {"error": {"code": "UNAUTHENTICATED", "message": "Log in to continue."}},
        ("www-authenticate", "Bearer"),
        id="http-exception",
    ),
    pytest.param(
        "POST",
        "/items",
        {"json": {"email": "a", "age": 1}, "headers": {"origin": "https://evil.example"}},
        403,
        {"error": {"code": "FORBIDDEN_ORIGIN", "message": "Request refused."}},
        None,
        id="foreign-origin",
    ),
    pytest.param(
        "POST",
        "/items",
        {"json": {"email": "a", "age": 1}, "headers": {"origin": FRONTEND_ORIGIN}},
        200,
        {"ok": "yes"},
        None,
        id="own-origin",
    ),
    pytest.param("GET", "/api/v1/auth/session", {}, 503, SERVICE_UNAVAILABLE, None, id="auth-off"),
]


@pytest.mark.parametrize(("method", "path", "kwargs", "status", "body", "header"), CONTRACTS)
async def test_error_contracts_are_unchanged(
    http: AsyncClient,
    method: str,
    path: str,
    kwargs: dict[str, object],
    status: int,
    body: dict[str, object],
    header: tuple[str, str] | None,
) -> None:
    response = await http.request(method, path, **kwargs)
    assert (response.status_code, response.json()) == (status, body)
    if header is not None:
        assert response.headers[header[0]] == header[1]
    assert SENTINEL not in response.text
    assert SENTINEL_EMAIL not in response.text


def test_unhandled_errors_wraps_every_other_middleware() -> None:
    # Outermost of the app's own middleware (inside Starlette's `ServerErrorMiddleware`), so an exception in
    # the origin guard is caught too. The app has no CORS middleware: the browser only talks to the web
    # server (ADR 0005).
    stack: list[object] = [entry.cls for entry in _app().user_middleware]
    assert stack == [UnhandledErrors, BaseHTTPMiddleware]
