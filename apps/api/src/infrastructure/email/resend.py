import asyncio
import logging
from functools import partial
from typing import Final, Literal
from uuid import uuid4

import httpx

from src.infrastructure.email import templates

logger = logging.getLogger(__name__)

RESEND_URL: Final = "https://api.resend.com/emails"
ATTEMPT_TIMEOUT_SECONDS: Final = 5.0
RETRY_BACKOFF_SECONDS: Final = (0.5, 1.0)
CLOSE_TIMEOUT_SECONDS: Final = 10.0

EmailKind = Literal["verification_code", "reset_code", "account_exists"]


def _retryable(status: int) -> bool:
    return status == 429 or status >= 500


class ResendMailer:
    """Sends through the Resend HTTP API (D-07); SMTP is blocked on the hosting plan we target.

    Each method only schedules the send and returns: an HTTP call inside the request would make a known
    e-mail (which gets a message) slower than an unknown one (which gets none), and leak which e-mails have
    an account (BR-011, BR-013). Sending never raises; a failure is logged with the e-mail kind and the
    HTTP status or exception class only, never the address, the code or the key.
    """

    def __init__(
        self,
        api_key: str,
        sender: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_backoff: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    ) -> None:
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=ATTEMPT_TIMEOUT_SECONDS,
            transport=transport,
        )
        self._sender = sender
        self._retry_backoff = retry_backoff
        self._pending: set[asyncio.Task[None]] = set()

    async def send_verification_code(self, to: str, code: str) -> None:
        self._schedule("verification_code", to, *templates.verification_code(code))

    async def send_reset_code(self, to: str, code: str) -> None:
        self._schedule("reset_code", to, *templates.reset_code(code))

    async def send_account_exists(self, to: str) -> None:
        self._schedule("account_exists", to, *templates.account_exists())

    async def aclose(self) -> None:
        """Wait a bounded time for the sends still in flight, then close the HTTP client."""
        if self._pending:
            _, unfinished = await asyncio.wait(set(self._pending), timeout=CLOSE_TIMEOUT_SECONDS)
            for task in unfinished:
                task.cancel()
            if unfinished:
                logger.warning("e-mail: %d send(s) dropped at shutdown", len(unfinished))
                await asyncio.gather(*unfinished, return_exceptions=True)
        await self._client.aclose()

    def _schedule(self, kind: EmailKind, to: str, subject: str, html: str) -> None:
        task = asyncio.create_task(self._deliver(kind, to, subject, html))
        self._pending.add(task)
        task.add_done_callback(partial(self._finished, kind))

    def _finished(self, kind: EmailKind, task: asyncio.Task[None]) -> None:
        self._pending.discard(task)
        if task.cancelled():
            return
        if (error := task.exception()) is not None:
            logger.warning("e-mail %s not sent: unexpected %s", kind, type(error).__name__)

    async def _deliver(self, kind: EmailKind, to: str, subject: str, html: str) -> None:
        payload = {"from": self._sender, "to": [to], "subject": subject, "html": html}
        headers = {"Idempotency-Key": str(uuid4())}
        failure = ""
        for attempt in range(len(self._retry_backoff) + 1):
            if attempt:
                await asyncio.sleep(self._retry_backoff[attempt - 1])
            try:
                async with asyncio.timeout(ATTEMPT_TIMEOUT_SECONDS):
                    response = await self._client.post(RESEND_URL, json=payload, headers=headers)
            except (httpx.TransportError, TimeoutError) as error:
                failure = type(error).__name__
                continue
            if response.is_success:
                return
            failure = f"HTTP {response.status_code}"
            if not _retryable(response.status_code):
                break
        logger.warning("e-mail %s not sent: %s", kind, failure)
