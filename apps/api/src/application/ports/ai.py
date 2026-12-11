import re
from collections.abc import Callable, Sequence
from typing import Final, Protocol

_IDENTIFIER: Final = re.compile(r"[A-Za-z0-9_]{1,63}")


class AiUnavailable(Exception):
    """No configured AI provider answered (ADR 0001); the caller leaves the assessment pending.

    Raised by a `TextModel` for an availability failure (timeout, 5xx, 429, network): the circuit counts it.
    `retry_after` is the wait in seconds the provider asked for (`Retry-After`), or None.
    """

    def __init__(self, *args: object, retry_after: float | None = None) -> None:
        super().__init__(*args)
        self.retry_after = retry_after


class AiRefused(AiUnavailable):
    """A call that cannot succeed now, so it is neither retried nor counted by the circuit (ADR 0001).

    A local refusal (open circuit, spent budget, guard store down) or a provider rejecting the request itself
    (a 4xx other than 429: wrong key, retired model). Callers still treat it as unavailable.
    """


class AiInvalidOutput(Exception):
    """The provider answered, but not with usable text. Requested again; never an availability failure."""


class AiOutputRejected(Exception):
    """A caller's semantic check refused an answer that matched its schema: discard it, ask again (BR-007).

    Raise it from the `check` given to `validated` or `validated_any` to ask for a new answer within the same
    AI operation; any other exception from the check propagates at once, with no further request. `reason`
    is an identifier from the caller's own fixed set (letters, digits, underscore, at most 63): it is logged,
    so it never carries the answer or candidate content.
    """

    def __init__(self, reason: str) -> None:
        if not _IDENTIFIER.fullmatch(reason):
            raise ValueError("AiOutputRejected reason must be an identifier: [A-Za-z0-9_]{1,63}")
        super().__init__(reason)
        self.reason = reason


class TextModel(Protocol):
    async def complete(self, system: str, user: str) -> str:
        """Return the model's JSON text. The caller validates it with a Pydantic schema (BR-007)."""
        ...


type ModelsFor = Callable[[str | None], Sequence[TextModel]]
"""The guarded models for one assessment id (None outside an assessment), in the ADR 0001 preference order:
the first is asked first and the next only when it gave no valid answer. The guard counts the assessment's
calls toward its cap."""
