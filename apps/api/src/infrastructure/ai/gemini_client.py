"""The raw Gemini call, as a `TextModel`: one request, the answer's text, and the ADR 0001 failure kinds.

It neither validates nor retries: `application.services.ai_output.validated` does both, above the guard, so
an invalid answer never counts as an availability failure. The key travels in the `x-goog-api-key` header,
never in the URL, where proxies and request logs keep it.
"""

import logging
from collections.abc import Mapping

import httpx

from src.application.ports.ai import AiInvalidOutput, AiRefused, AiUnavailable
from src.application.services.ai_operation import ai_operation
from src.infrastructure.ai.http import post_in_operation, unavailable

logger = logging.getLogger(__name__)

PROVIDER = "gemini"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_SECONDS = 15.0


class GeminiTextModel:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        response_schema: Mapping[str, object] | None = None,
        temperature: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """`response_schema` asks for JSON in that shape; without it the answer is plain text (the probe)."""
        if not api_key or not model:
            raise RuntimeError("GEMINI_API_KEY and GEMINI_MODEL must both be set")
        self._api_key = api_key
        self._url = f"{BASE_URL}/{model}:generateContent"
        self._transport = transport
        self._client = client
        config: dict[str, object] = {}
        if response_schema is not None:
            config = {"responseMimeType": "application/json", "responseSchema": response_schema}
        if temperature is not None:
            config["temperature"] = temperature
        self._config = config

    async def complete(self, system: str, user: str) -> str:
        payload: dict[str, object] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
        }
        if self._config:
            payload["generationConfig"] = self._config
        try:
            with ai_operation():
                response = await post_in_operation(
                    provider=PROVIDER,
                    url=self._url,
                    payload=payload,
                    headers={"x-goog-api-key": self._api_key},
                    attempt_seconds=TIMEOUT_SECONDS,
                    client=self._client,
                    transport=self._transport,
                )
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            status = err.response.status_code
            # The status only: an httpx error message carries the URL, a body may echo the prompt.
            logger.warning("Gemini call failed: status=%s", status)
            if status == 429 or status >= 500:
                raise unavailable(PROVIDER, err.response) from err
            raise AiRefused(PROVIDER) from err
        except httpx.HTTPError as err:
            logger.warning("Gemini call failed: %s", type(err).__name__)
            raise AiUnavailable(PROVIDER) from err
        try:
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        except (ValueError, LookupError, TypeError) as err:
            # No text, e.g. an answer blocked by a safety filter: the provider is up, the answer unusable.
            raise AiInvalidOutput(PROVIDER) from err
        if not isinstance(text, str):
            raise AiInvalidOutput(PROVIDER)
        return text
