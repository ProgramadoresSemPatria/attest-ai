"""One AI attempt's HTTP request inside the AI operation (ADR 0001). Mocked transports only, no live call."""

import asyncio
import time
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
from pydantic import BaseModel

from src.application.ports.ai import AiRefused, AiUnavailable, TextModel
from src.application.services import ai_output
from src.application.services.ai_operation import ai_operation, independent_ai_operation
from src.application.services.ai_output import validated_any
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.infrastructure.ai.groq_client import GroqTextModel
from src.infrastructure.ai.http import ai_http_client, post_in_operation

pytestmark = pytest.mark.anyio

GEMINI_OK = {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
GROQ_OK = {"choices": [{"message": {"content": '{"ok": true}'}}]}


class SlowDrip(httpx.AsyncByteStream):
    """A body that never ends: one byte every 50 ms, which no per-chunk read timeout ever stops."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b" "


def drip(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, stream=SlowDrip())


async def test_the_deadline_bounds_reading_a_slow_response() -> None:
    model = GeminiTextModel("g-key", "m", transport=httpx.MockTransport(drip))
    started = time.monotonic()

    with ai_operation(timeout_seconds=0.3, max_requests=5) as operation, pytest.raises(AiRefused):
        await model.complete("s", "u")

    assert time.monotonic() - started < 1.0
    assert operation.requests_made == 1


async def test_the_attempts_own_limit_bounds_a_slow_response_as_the_providers_failure() -> None:
    async with ai_http_client(transport=httpx.MockTransport(drip)) as client:
        with ai_operation(timeout_seconds=60, max_requests=5), pytest.raises(AiUnavailable) as caught:
            await post_in_operation(
                provider="gemini",
                url="https://provider.test/x",
                payload={},
                headers={},
                attempt_seconds=0.2,
                client=client,
                transport=None,
            )

    # The provider's own slowness: an availability failure the circuit counts, not a local refusal.
    assert type(caught.value) is AiUnavailable


async def test_a_spent_operation_sends_nothing() -> None:
    sent: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=GEMINI_OK)

    model = GeminiTextModel("g-key", "m", transport=httpx.MockTransport(handle))
    with ai_operation(timeout_seconds=60, max_requests=1) as operation:
        assert await model.complete("s", "u") == '{"ok": true}'
        with pytest.raises(AiRefused):
            await model.complete("s", "u")

    assert len(sent) == 1
    assert operation.requests_made == 1


async def test_a_request_outside_an_operation_is_a_programming_error() -> None:
    with pytest.raises(RuntimeError, match="inside ai_operation"):
        await post_in_operation(
            provider="gemini",
            url="https://x.test",
            payload={},
            headers={},
            attempt_seconds=1,
            client=None,
            transport=None,
        )


async def test_a_direct_model_call_runs_in_its_own_bounded_operation() -> None:
    model = GroqTextModel(
        "q-key", "m", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=GROQ_OK))
    )

    assert await model.complete("s", "u") == '{"ok": true}'


@pytest.mark.parametrize(
    ("model", "status"),
    [
        (lambda t: GeminiTextModel("g-key", "m", transport=t), 429),
        (lambda t: GeminiTextModel("g-key", "m", transport=t), 503),
        (lambda t: GroqTextModel("q-key", "m", transport=t), 429),
        (lambda t: GroqTextModel("q-key", "m", transport=t), 500),
    ],
)
async def test_an_availability_failure_carries_retry_after(
    model: Callable[[httpx.AsyncBaseTransport], TextModel], status: int
) -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(status, headers={"Retry-After": "7"}))

    with pytest.raises(AiUnavailable) as caught:
        await model(transport).complete("s", "u")

    assert type(caught.value) is AiUnavailable
    assert caught.value.retry_after == 7.0


async def test_without_retry_after_the_failure_carries_none() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(503))

    with pytest.raises(AiUnavailable) as caught:
        await GeminiTextModel("g-key", "m", transport=transport).complete("s", "u")

    assert caught.value.retry_after is None


async def test_both_providers_send_through_the_one_shared_client() -> None:
    hosts: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json=GEMINI_OK if "google" in request.url.host else GROQ_OK)

    async with ai_http_client(transport=httpx.MockTransport(handle)) as client:
        # The models get no transport of their own: the only way to reach the mock is the shared client.
        gemini = GeminiTextModel("g-key", "m", client=client)
        groq = GroqTextModel("q-key", "m", client=client)
        assert await gemini.complete("s", "u") == '{"ok": true}'
        assert await groq.complete("s", "u") == '{"ok": true}'
        assert not client.is_closed

    assert hosts == ["generativelanguage.googleapis.com", "api.groq.com"]


async def test_the_shared_client_follows_no_redirect() -> None:
    async with ai_http_client() as client:
        assert client.follow_redirects is False


# A task that outlives the operation it was started in


class Ok(BaseModel):
    ok: bool


def counting(sent: list[httpx.Request]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=GEMINI_OK)

    return httpx.MockTransport(handle)


async def test_a_task_after_its_operation_closed_sends_nothing() -> None:
    sent: list[httpx.Request] = []
    model = GeminiTextModel("g-key", "m", transport=counting(sent))
    release = asyncio.Event()

    async def child() -> None:
        await release.wait()
        await model.complete("s", "u")

    with ai_operation(timeout_seconds=60, max_requests=5) as operation:
        task = asyncio.create_task(child())
    release.set()
    with pytest.raises(AiRefused):
        await task

    # Budget and time were left, but the operation was over: nothing sent or counted.
    assert sent == []
    assert operation.requests_made == 0


async def test_validation_in_a_task_after_close_gives_up_without_a_request() -> None:
    sent: list[httpx.Request] = []
    model = GeminiTextModel("g-key", "m", transport=counting(sent))
    release = asyncio.Event()

    async def child() -> Ok:
        await release.wait()
        return await validated_any([model, model], "s", "u", Ok)

    with ai_operation(timeout_seconds=60, max_requests=5):
        task = asyncio.create_task(child())
    release.set()
    with pytest.raises(AiUnavailable):
        await task

    assert sent == []


async def test_closing_the_operation_stops_a_task_waiting_to_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.2, 0.2))
    sent: list[httpx.Request] = []
    first_sent = asyncio.Event()

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        first_sent.set()
        return httpx.Response(503)

    model = GeminiTextModel("g-key", "m", transport=httpx.MockTransport(handle))

    async def child() -> Ok:
        return await validated_any([model], "s", "u", Ok)

    with ai_operation(timeout_seconds=60, max_requests=5):
        task = asyncio.create_task(child())
        await first_sent.wait()  # the child is now in its 0.2 s backoff, inside this operation
    with pytest.raises(AiUnavailable):
        await task

    # The retry after the backoff would have been the second request: the closed operation refused it.
    assert len(sent) == 1


async def test_a_background_job_with_its_own_operation_still_sends() -> None:
    sent: list[httpx.Request] = []
    model = GeminiTextModel("g-key", "m", transport=counting(sent))
    release = asyncio.Event()

    async def job() -> str:
        await release.wait()
        with independent_ai_operation(timeout_seconds=10, max_requests=1):
            return await model.complete("s", "u")

    with ai_operation(timeout_seconds=60, max_requests=5) as request:
        task = asyncio.create_task(job())
    release.set()

    assert await task == '{"ok": true}'
    assert len(sent) == 1
    assert request.requests_made == 0
