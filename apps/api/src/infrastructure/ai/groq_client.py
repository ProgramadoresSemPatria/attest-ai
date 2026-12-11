"""The raw Groq call, as a `TextModel`: one request, the answer's text, and the ADR 0001 failure kinds.

Like the Gemini one, it neither validates nor retries (`application.services.ai_output` does both, above the
guard). The key travels in the `Authorization` header, never in the URL.
"""

import logging
from typing import Any

import httpx

from src.application.ports.ai import AiInvalidOutput, AiRefused, AiUnavailable

logger = logging.getLogger(__name__)

PROVIDER = "groq"
URL = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_SECONDS = 15.0
# Groq answers these when the model, not the request, failed: 400 when JSON mode got no valid JSON, 422
# when the output could not be followed. The answer is unusable but the provider is up: request it again.
INVALID_OUTPUT_STATUSES = frozenset({400, 422})


class GroqTextModel:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        json_output: bool = False,
        temperature: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """`json_output` turns on JSON mode; without it the answer is plain text (the probe)."""
        if not api_key or not model:
            raise RuntimeError("GROQ_API_KEY and GROQ_MODEL must both be set")
        self._api_key = api_key
        self._model = model
        self._json_output = json_output
        self._temperature = temperature
        self._transport = transport

    async def complete(self, system: str, user: str) -> str:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._json_output:
            payload["response_format"] = {"type": "json_object"}
        if self._temperature is not None:
            payload["temperature"] = self._temperature
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                response = await client.post(
                    URL, json=payload, headers={"Authorization": f"Bearer {self._api_key}"}
                )
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            status = err.response.status_code
            # The status only: a body may echo the prompt, which carries candidate content.
            logger.warning("Groq call failed: status=%s", status)
            if status == 429 or status >= 500:
                raise AiUnavailable(PROVIDER) from err
            if status in INVALID_OUTPUT_STATUSES:
                raise AiInvalidOutput(PROVIDER) from err
            raise AiRefused(PROVIDER) from err
        except httpx.HTTPError as err:
            logger.warning("Groq call failed: %s", type(err).__name__)
            raise AiUnavailable(PROVIDER) from err
        try:
            text = response.json()["choices"][0]["message"]["content"]
        except (ValueError, LookupError, TypeError) as err:
            raise AiInvalidOutput(PROVIDER) from err
        if not isinstance(text, str) or not text:
            raise AiInvalidOutput(PROVIDER)
        return text
