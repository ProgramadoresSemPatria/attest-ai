from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def origin_guard(
    allowed: frozenset[str],
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Refuse state-changing requests sent by another site (CSRF defence, BR-012).

    Browsers send `Origin` on every cross-site POST; a request without it comes from a
    non-browser client, which cannot ride the candidate's cookie, so it passes.
    """

    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        origin = request.headers.get("origin")
        if request.method in _UNSAFE_METHODS and origin is not None and origin not in allowed:
            return error_response(ErrorCode.FORBIDDEN_ORIGIN)
        return await call_next(request)

    return guard
