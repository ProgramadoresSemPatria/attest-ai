from collections.abc import Callable, Sequence
from typing import Protocol


class AiUnavailable(Exception):
    """No configured AI provider answered (ADR 0001); the caller leaves the assessment pending.

    Raised by a `TextModel` for an availability failure (timeout, 5xx, 429, network): the circuit counts it.
    """


class AiRefused(AiUnavailable):
    """A call that cannot succeed now, so it is neither retried nor counted by the circuit (ADR 0001).

    A local refusal (open circuit, spent budget, guard store down) or a provider rejecting the request itself
    (a 4xx other than 429: wrong key, retired model). Callers still treat it as unavailable.
    """


class AiInvalidOutput(Exception):
    """The provider answered, but not with usable text. Requested again; never an availability failure."""


class TextModel(Protocol):
    async def complete(self, system: str, user: str) -> str:
        """Return the model's JSON text. The caller validates it with a Pydantic schema (BR-007)."""
        ...


type ModelsFor = Callable[[str | None], Sequence[TextModel]]
"""The guarded models for one assessment id (None outside an assessment), in the ADR 0001 preference order:
the first is asked first and the next only when it gave no valid answer. The guard counts the assessment's
calls toward its cap."""
