"""The last line for an exception no handler took: a sanitized log entry and the standard 500 body.

A pure ASGI middleware, added after every other one so it wraps them all. It catches the exception inside
Starlette's `ServerErrorMiddleware`, which would otherwise re-raise it after answering, and uvicorn would then
log the whole chain ("Exception in ASGI application").

No exception message is logged, this project's own included: a message is free text, and a database error's
quotes stored values (PostgreSQL's DETAIL repeats the failing row or key, asyncpg a refused argument, SQLite's
decoders the text they could not parse). What is logged instead: the type of each exception in the chain, its
stack frames (file, line, function and source line, no local values) and the allowlisted attributes below.
"""

import logging
import re
import traceback
from enum import Enum
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response, with_request_headers

_logger = logging.getLogger(__name__)

# Attributes logged when present, each only if its value is an identifier. `code` and `rule` only as enum
# members (a fixed, declared set: `AppError.code`, `InvalidCertificateRecord.rule`): a plain string under
# those names could be an e-mail code. The rest: this project's fixed reasons and field names, and the
# identifiers database drivers set (asyncpg: `sqlstate`, `*_name`; sqlite3: `sqlite_errorname`).
_ENUM_ONLY: Final = ("code", "rule")
_IDENTIFIERS: Final = (
    "reason",
    "field",
    "sqlstate",
    "sqlite_errorname",
    "schema_name",
    "table_name",
    "column_name",
    "constraint",
    "constraint_name",
)
_IDENTIFIER: Final = re.compile(r"[A-Za-z0-9_]{1,63}")
_CAUSE: Final = "\nThe above exception was the direct cause of the following exception:\n\n"
_CONTEXT: Final = "\nDuring handling of the above exception, another exception occurred:\n\n"


class UnhandledErrors:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as error:  # noqa: BLE001 (the crash middleware: every error is logged sanitized)
            # The route template, not the path: a path can hold an identifier (a certificate hash).
            _logger.error(
                "Unhandled error on %s %s\n%s", scope["method"], _route(scope), describe_exception(error)
            )
            if not started:
                # A route that opted in (`mark_no_store`) keeps `no-store` on this answer too.
                crashed = with_request_headers(scope, error_response(ErrorCode.INTERNAL_ERROR))
                await crashed(scope, receive, send)


def describe_exception(error: BaseException) -> str:
    """A traceback in Python's layout, oldest exception first, with no message but this project's own."""
    chain: list[tuple[BaseException, str]] = []
    seen: set[int] = set()
    current: BaseException | None = error
    link = ""
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append((current, link))
        if current.__cause__ is not None:
            current, link = current.__cause__, _CAUSE
        elif current.__context__ is not None and not current.__suppress_context__:
            current, link = current.__context__, _CONTEXT
        else:
            current = None

    parts: list[str] = []
    for index, (exception, _) in enumerate(reversed(chain)):
        if index:
            # The link stored with an exception leads to the one before it in this oldest-first order.
            parts.append(chain[len(chain) - index][1])
        parts.append("Traceback (most recent call last):\n")
        parts.extend(traceback.format_list(traceback.extract_tb(exception.__traceback__)))
        parts.append(_headline(exception) + "\n")
    return "".join(parts)


def _headline(error: BaseException) -> str:
    cls = type(error)
    metadata = [
        f"{attribute}={value}"
        for attribute in (*_ENUM_ONLY, *_IDENTIFIERS)
        if (value := _diagnostic(attribute, getattr(error, attribute, None))) is not None
    ]
    if isinstance(error, BaseExceptionGroup):
        metadata.append(f"sub_exceptions={len(error.exceptions)}")
    headline = f"{cls.__module__}.{cls.__qualname__} (message not logged)"
    return f"{headline} [{' '.join(metadata)}]" if metadata else headline


def _diagnostic(attribute: str, value: object) -> str | None:
    if attribute in _ENUM_ONLY:
        if not isinstance(value, Enum):
            return None
        value = value.value
    elif type(value) is not str:
        return None
    return value if isinstance(value, str) and _IDENTIFIER.fullmatch(value) else None


def _route(scope: Scope) -> str:
    template = getattr(scope.get("route"), "path", None)
    return template if isinstance(template, str) else "(unmatched route)"
