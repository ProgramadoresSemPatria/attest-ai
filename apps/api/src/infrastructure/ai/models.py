"""Gemini and Groq over their HTTP APIs with httpx, no SDK (ADR 0001). Each attempt has a timeout; 429, 5xx
and network errors get at most 2 retries with growing backoff. Logs carry the provider and the status only,
never the prompt, the candidate's code or the key."""

import asyncio
import logging
from typing import Any, Final, Literal

import httpx

from src.application.ports.ai import AiUnavailable, TextModel
from src.config import Settings

logger = logging.getLogger(__name__)

GEMINI_URL: Final = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL: Final = "https://api.groq.com/openai/v1/chat/completions"
ATTEMPT_TIMEOUT_SECONDS: Final = 20.0
RETRY_BACKOFF_SECONDS: Final = (0.5, 1.0)


class _HttpModel:
    name: str

    def __init__(
        self,
        headers: dict[str, str],
        *,
        transport: httpx.AsyncBaseTransport | None,
        retry_backoff: tuple[float, ...],
    ) -> None:
        self._client = httpx.AsyncClient(
            headers=headers, timeout=ATTEMPT_TIMEOUT_SECONDS, transport=transport
        )
        self._retry_backoff = retry_backoff

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _post(self, url: str, payload: dict[str, Any]) -> Any:
        failure = ""
        for attempt in range(len(self._retry_backoff) + 1):
            if attempt:
                await asyncio.sleep(self._retry_backoff[attempt - 1])
            try:
                async with asyncio.timeout(ATTEMPT_TIMEOUT_SECONDS):
                    response = await self._client.post(url, json=payload)
            except (httpx.TransportError, TimeoutError) as error:
                failure = type(error).__name__
                continue
            if response.is_success:
                try:
                    return response.json()
                except ValueError:
                    failure = "invalid JSON"
                    break
            failure = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        logger.warning("AI %s unavailable: %s", self.name, failure)
        raise AiUnavailable(self.name)

    def _text(self, read: Any) -> str:
        try:
            text = read()
        except KeyError, IndexError, TypeError:
            text = None
        if not isinstance(text, str):
            logger.warning("AI %s unavailable: answer without text", self.name)
            raise AiUnavailable(self.name)
        return text


class GeminiModel(_HttpModel):
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_backoff: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    ) -> None:
        super().__init__({"x-goog-api-key": api_key}, transport=transport, retry_backoff=retry_backoff)
        self._url = GEMINI_URL.format(model=model)

    async def complete(self, system: str, user: str) -> str:
        body = await self._post(
            self._url,
            {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
        )
        return self._text(lambda: body["candidates"][0]["content"]["parts"][0]["text"])


class GroqModel(_HttpModel):
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_backoff: tuple[float, ...] = RETRY_BACKOFF_SECONDS,
    ) -> None:
        super().__init__(
            {"Authorization": f"Bearer {api_key}"}, transport=transport, retry_backoff=retry_backoff
        )
        self._model = model

    async def complete(self, system: str, user: str) -> str:
        body = await self._post(
            GROQ_URL,
            {
                "model": self._model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_object"},
            },
        )
        return self._text(lambda: body["choices"][0]["message"]["content"])


class FallbackModel:
    def __init__(self, primary: TextModel, secondary: TextModel) -> None:
        self.primary = primary
        self.secondary = secondary

    async def complete(self, system: str, user: str) -> str:
        try:
            return await self.primary.complete(system, user)
        except AiUnavailable:
            return await self.secondary.complete(system, user)


def model_for(settings: Settings, *, prefer: Literal["gemini", "groq"]) -> TextModel | None:
    """The challenge and the grading prefer Gemini, the interview Groq; the other one is the fallback."""
    gemini = (
        GeminiModel(settings.gemini_api_key.get_secret_value(), settings.gemini_model)
        if settings.gemini_configured
        else None
    )
    groq = (
        GroqModel(settings.groq_api_key.get_secret_value(), settings.groq_model)
        if settings.groq_configured
        else None
    )
    primary, secondary = (gemini, groq) if prefer == "gemini" else (groq, gemini)
    if primary and secondary:
        return FallbackModel(primary, secondary)
    return primary or secondary
