"""The raw Groq call, as a `TextModel`: one request, the answer's text, and the ADR 0001 failure kinds.

Like the Gemini one, it neither validates nor retries (`application.services.ai_output` does both, above the
guard). The key travels in the `Authorization` header, never in the URL.
"""

import logging

import httpx

from src.application.ports.ai import AiInvalidOutput, AiRefused, AiUnavailable
from src.application.services.ai_operation import ai_operation
from src.infrastructure.ai.http import post_in_operation, unavailable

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
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """`json_output` turns on JSON mode; without it the answer is plain text (the probe)."""
        if not api_key or not model:
            raise RuntimeError("GROQ_API_KEY and GROQ_MODEL must both be set")
        self._api_key = api_key
        self._model = model
        self._json_output = json_output
        self._temperature = temperature
        self._transport = transport
        self._client = client

    async def complete(self, system: str, user: str) -> str:
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self._json_output:
            payload["response_format"] = {"type": "json_object"}
        if self._temperature is not None:
            payload["temperature"] = self._temperature
        try:
            with ai_operation():
                response = await post_in_operation(
                    provider=PROVIDER,
                    url=URL,
                    payload=payload,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    attempt_seconds=TIMEOUT_SECONDS,
                    client=self._client,
                    transport=self._transport,
                )
            response.raise_for_status()
        except httpx.HTTPStatusError as err:
            status = err.response.status_code
            # The status only: a body may echo the prompt, which carries candidate content.
            logger.warning("Groq call failed: status=%s", status)
            if status == 429 or status >= 500:
                raise unavailable(PROVIDER, err.response) from err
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
