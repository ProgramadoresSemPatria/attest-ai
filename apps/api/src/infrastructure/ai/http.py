"""The HTTP request of one AI attempt, inside the running AI operation (ADR 0001).

- One `httpx.AsyncClient` for every provider (`ai_http_client`): `main.py` opens it and closes it at
  shutdown. A model built without one opens and closes its own per request (tests, older callers).
- The request is counted in the operation before it is sent; with nothing left, it is refused (`AiRefused`)
  and nothing is sent.
- The whole request, connection, upload and reading the response included, runs under one wall-clock limit:
  `asyncio.timeout`, not only httpx's per-phase timeouts, whose read timeout restarts with every chunk. The
  limit is the attempt's own, cut to what is left of the operation. A timeout at the attempt's own limit is
  the provider's (`AiUnavailable`, which the circuit counts); one cut short by the operation is not
  (`AiRefused`), so a spent operation never opens a provider's circuit.
"""

import asyncio
import logging
from collections.abc import Mapping

import httpx

from src.application.ports.ai import AiRefused, AiUnavailable
from src.application.services.ai_operation import current_ai_operation
from src.infrastructure.ai.retry_after import retry_after_seconds
from src.utils.time import utc_now

logger = logging.getLogger(__name__)

# httpx's own per-phase limit on the shared client; each attempt's wall-clock limit is set per request.
REQUEST_TIMEOUT_SECONDS = 15.0


def ai_http_client(
    *, timeout: float = REQUEST_TIMEOUT_SECONDS, transport: httpx.AsyncBaseTransport | None = None
) -> httpx.AsyncClient:
    """The client every AI provider shares; its owner closes it (`aclose`)."""
    return httpx.AsyncClient(timeout=timeout, transport=transport, follow_redirects=False)


async def post_in_operation(
    *,
    provider: str,
    url: str,
    payload: Mapping[str, object],
    headers: Mapping[str, str],
    attempt_seconds: float,
    client: httpx.AsyncClient | None,
    transport: httpx.AsyncBaseTransport | None,
) -> httpx.Response:
    """Send one counted POST within the running AI operation and return the read response, any status.

    Must run inside `ai_operation()`: the caller opens or joins it.
    """
    operation = current_ai_operation()
    if operation is None:
        raise RuntimeError("an AI request must run inside ai_operation()")
    if not operation.reserve_request():
        state = "closed" if operation.closed else "spent"
        logger.warning("%s call refused: AI operation %s", provider, state)
        raise AiRefused(provider)
    limit = operation.attempt_timeout(attempt_seconds)
    try:
        async with asyncio.timeout(limit):
            if client is not None:
                return await client.post(url, json=dict(payload), headers=dict(headers))
            async with httpx.AsyncClient(timeout=attempt_seconds, transport=transport) as own:
                return await own.post(url, json=dict(payload), headers=dict(headers))
    except TimeoutError as err:
        cut = limit < attempt_seconds
        logger.warning("%s call timed out: cut_by_operation=%s", provider, cut)
        if cut:
            raise AiRefused(provider) from err
        raise AiUnavailable(provider) from err


def unavailable(provider: str, response: httpx.Response) -> AiUnavailable:
    """An availability failure (429 or 5xx) carrying the wait the provider asked for, if any."""
    wait = retry_after_seconds(response.headers.get("retry-after"), now=utc_now())
    return AiUnavailable(provider, retry_after=wait)
