import asyncio
import json
import logging
from collections.abc import Callable

import httpx
import pytest

from src.application.ports.ai import AiUnavailable, TextModel
from src.config import Settings
from src.infrastructure.ai.models import FallbackModel, GeminiModel, GroqModel, model_for
from tests.conftest import make_settings

Handler = Callable[[httpx.Request], httpx.Response]
NO_WAIT = (0.0, 0.0)


def gemini_ok(text: str) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


def groq_ok(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def recording(responses: list[httpx.Response | Exception]) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = responses[min(len(seen), len(responses)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return httpx.MockTransport(handle), seen


def gemini(transport: httpx.MockTransport) -> GeminiModel:
    return GeminiModel("g-key", "gemini-model-id", transport=transport, retry_backoff=NO_WAIT)


def groq(transport: httpx.MockTransport) -> GroqModel:
    return GroqModel("q-key", "groq-model-id", transport=transport, retry_backoff=NO_WAIT)


def test_gemini_sends_the_key_in_a_header_and_returns_the_text() -> None:
    transport, seen = recording([gemini_ok('{"ok": true}')])
    assert asyncio.run(gemini(transport).complete("system", "user")) == '{"ok": true}'
    request = seen[0]
    assert request.headers["x-goog-api-key"] == "g-key"
    assert "g-key" not in str(request.url)
    assert request.url.path.endswith("/models/gemini-model-id:generateContent")
    body = json.loads(request.content)
    assert body["systemInstruction"]["parts"][0]["text"] == "system"
    assert body["contents"][0]["parts"][0]["text"] == "user"


def test_groq_sends_a_bearer_key_and_the_model_and_returns_the_text() -> None:
    transport, seen = recording([groq_ok('{"ok": true}')])
    assert asyncio.run(groq(transport).complete("system", "user")) == '{"ok": true}'
    request = seen[0]
    assert request.headers["authorization"] == "Bearer q-key"
    body = json.loads(request.content)
    assert body["model"] == "groq-model-id"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_retries_twice_on_server_errors_and_timeouts() -> None:
    transport, seen = recording([httpx.Response(503), httpx.ReadTimeout("slow"), gemini_ok("{}")])
    assert asyncio.run(gemini(transport).complete("s", "u")) == "{}"
    assert len(seen) == 3


def test_gives_up_after_two_retries() -> None:
    transport, seen = recording([httpx.Response(429)])
    with pytest.raises(AiUnavailable):
        asyncio.run(groq(transport).complete("s", "u"))
    assert len(seen) == 3


def test_a_client_error_is_not_retried() -> None:
    transport, seen = recording([httpx.Response(400)])
    with pytest.raises(AiUnavailable):
        asyncio.run(gemini(transport).complete("s", "u"))
    assert len(seen) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"candidates": [{"finishReason": "SAFETY"}]}),
        httpx.Response(200, text="not json"),
    ],
)
def test_an_answer_without_text_counts_as_unavailable(response: httpx.Response) -> None:
    transport, _ = recording([response])
    with pytest.raises(AiUnavailable):
        asyncio.run(gemini(transport).complete("s", "u"))


def test_failures_are_logged_without_the_prompt_or_the_key(caplog: pytest.LogCaptureFixture) -> None:
    transport, _ = recording([httpx.Response(503)])
    with caplog.at_level(logging.WARNING), pytest.raises(AiUnavailable):
        asyncio.run(gemini(transport).complete("secret system", "candidate code"))
    assert "HTTP 503" in caplog.text
    for secret in ("secret system", "candidate code", "g-key"):
        assert secret not in caplog.text


class Fixed:
    def __init__(self, answer: str | None) -> None:
        self.answer = answer
        self.calls = 0

    async def complete(self, system: str, user: str) -> str:
        self.calls += 1
        if self.answer is None:
            raise AiUnavailable("down")
        return self.answer


def test_adr0001_the_fallback_answers_when_the_primary_fails() -> None:
    primary, secondary = Fixed(None), Fixed("from fallback")
    assert asyncio.run(FallbackModel(primary, secondary).complete("s", "u")) == "from fallback"


def test_adr0001_the_fallback_is_not_called_when_the_primary_answers() -> None:
    primary, secondary = Fixed("from primary"), Fixed("from fallback")
    assert asyncio.run(FallbackModel(primary, secondary).complete("s", "u")) == "from primary"
    assert secondary.calls == 0


def test_adr0001_both_failing_is_unavailable() -> None:
    with pytest.raises(AiUnavailable):
        asyncio.run(FallbackModel(Fixed(None), Fixed(None)).complete("s", "u"))


def settings(gemini_on: bool, groq_on: bool) -> Settings:
    providers: dict[str, str] = {}
    if gemini_on:
        providers |= {"gemini_api_key": "g-key", "gemini_model": "gemini-model-id"}
    if groq_on:
        providers |= {"groq_api_key": "q-key", "groq_model": "groq-model-id"}
    return make_settings(**providers)


def kinds(model: TextModel | None) -> list[str]:
    if isinstance(model, FallbackModel):
        return [type(model.primary).__name__, type(model.secondary).__name__]
    return [type(model).__name__] if model else []


def test_adr0001_challenge_prefers_gemini_and_interview_prefers_groq() -> None:
    both = settings(gemini_on=True, groq_on=True)
    assert kinds(model_for(both, prefer="gemini")) == ["GeminiModel", "GroqModel"]
    assert kinds(model_for(both, prefer="groq")) == ["GroqModel", "GeminiModel"]


def test_adr0001_one_configured_provider_serves_alone() -> None:
    assert kinds(model_for(settings(gemini_on=False, groq_on=True), prefer="gemini")) == ["GroqModel"]
    assert kinds(model_for(settings(gemini_on=True, groq_on=False), prefer="groq")) == ["GeminiModel"]
    assert model_for(settings(gemini_on=False, groq_on=False), prefer="gemini") is None
