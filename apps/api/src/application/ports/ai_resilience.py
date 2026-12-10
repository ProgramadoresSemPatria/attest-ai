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

    async def open(self, provider: str, *, cooldown_seconds: int, max_open_seconds: int) -> None:
        """Skip the provider; no trial call for `cooldown_seconds`, closed anyway after `max_open_seconds`.

        Opening an open circuit restarts both: the cool-down and the safety limit.
        """
        ...

    async def due_for_trial(self, provider: str) -> bool:
        """True when the circuit is open and its cool-down is over: the probe may make a trial call."""
        ...

    async def close(self, provider: str) -> None: ...
