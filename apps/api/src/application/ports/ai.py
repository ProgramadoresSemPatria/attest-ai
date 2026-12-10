from typing import Protocol


class AiUnavailable(Exception):
    """No configured AI provider answered (ADR 0001); the caller leaves the assessment pending."""


class TextModel(Protocol):
    async def complete(self, system: str, user: str) -> str:
        """Return the model's JSON text. The caller validates it with a Pydantic schema (BR-007)."""
        ...
