from typing import Protocol

from src.application.ports.ai import AiUnavailable


class AiRateLimited(AiUnavailable):
    """An AI call refused by a local limit (per-minute budget or per-assessment cap) before the provider.

    Callers treat it as unavailable (ADR 0001); the circuit never counts it.
    """


class CircuitStore(Protocol):
    """Whether a provider's circuit is open, shared across API instances (ADR 0001).

    Implementations fail closed: when the store is down they raise `AppError(SERVICE_UNAVAILABLE)`.
    """

    async def is_open(self, provider: str) -> bool: ...

    async def open(self, provider: str, seconds: int) -> None:
        """Skip the provider for `seconds`; the circuit closes by itself afterwards."""
        ...

    async def close(self, provider: str) -> None: ...
