"""One Gemini call that returns only schema-validated output (BR-007), with ADR 0001's retries.

The key travels in the `x-goog-api-key` header, never in the URL, where proxies and request logs keep it.
"""

import asyncio
import logging
from collections.abc import Mapping

import httpx
from pydantic import BaseModel, ValidationError

from src.domain.exceptions.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
TIMEOUT_SECONDS = 15.0
# Wait before each retry: at most 2 retries, each waiting longer (ADR 0001).
RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0)


class GeminiClient:
    def __init__(
        self, api_key: str, model: str, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if not api_key or not model:
            raise RuntimeError("GEMINI_API_KEY and GEMINI_MODEL must both be set")
        self._api_key = api_key
        self._url = f"{BASE_URL}/{model}:generateContent"
        self._transport = transport

    async def generate[T: BaseModel](
        self, text: str, response_schema: Mapping[str, object], temperature: float, output: type[T]
    ) -> T:
        """Return the model's answer validated by `output`; invalid output is discarded and asked again.

        After the last retry the call is refused (SERVICE_UNAVAILABLE): never a stand-in value.
        """
        payload: dict[str, object] = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
                "temperature": temperature,
            },
        }
        for delay in (0.0, *RETRY_DELAYS):
            if delay:
                await asyncio.sleep(delay)
            try:
                async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                    response = await client.post(
                        self._url, json=payload, headers={"x-goog-api-key": self._api_key}
                    )
                response.raise_for_status()
                answer = response.json()["candidates"][0]["content"]["parts"][0]["text"]
                return output.model_validate_json(answer)
            except (httpx.HTTPError, ValidationError, ValueError, LookupError, TypeError) as err:
                # The class only: an httpx error message carries the URL, a body may echo the prompt.
                logger.warning("Gemini call failed: %s", type(err).__name__)
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
