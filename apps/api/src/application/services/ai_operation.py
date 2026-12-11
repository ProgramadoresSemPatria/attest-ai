"""The limits of one logical AI operation (ADR 0001, BR-007): one deadline and one request budget.

A logical operation is everything one answer costs: every outbound HTTP request, each transport retry and
its wait, the fallback to the other provider and every regeneration of invalid output. All of them draw from
the same `AiOperation`, so none of them can extend the operation by starting limits of its own.

- The deadline is absolute, on a monotonic clock, fixed when the operation starts.
- `reserve_request` counts an outbound request before it is sent, so a request that fails or times out still
  counts. It refuses once the budget is spent or the deadline has passed.
- `pause` waits only when the whole wait ends before the deadline; otherwise it returns False at once.

`ai_operation()` starts an operation, or joins the one already running in this context: a nested call never
resets the deadline or the count, and ignores the limits it was given. Every entry point (a model's
`complete`, the composed fallback model, `complete_structured`, a use case) opens one, so a direct call is
bounded too, by the defaults below when nothing outside set limits. The operation lives in a ContextVar:
tasks started inside it share it (they are the same operation); an operation started in one task is never
seen by another, so concurrent operations never share a budget. Leaving the block, by return, error or
cancellation, removes the operation it started.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Final

type Clock = Callable[[], float]
type Sleep = Callable[[float], Awaitable[None]]

# Used when the outermost caller sets no limits: the most a direct model call may cost.
DEFAULT_TIMEOUT_SECONDS: Final = 60.0
DEFAULT_MAX_REQUESTS: Final = 6


class AiOperation:
    def __init__(self, *, deadline: float, max_requests: int, clock: Clock, sleep: Sleep) -> None:
        self.deadline = deadline
        self.max_requests = max_requests
        self._clock = clock
        self._sleep = sleep
        self._requests_made = 0

    @property
    def requests_made(self) -> int:
        """Outbound requests attempted so far, whatever their outcome."""
        return self._requests_made

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - self._clock())

    def remaining_requests(self) -> int:
        return self.max_requests - self._requests_made

    def exhausted(self) -> bool:
        return self.remaining_requests() <= 0 or self.remaining_seconds() <= 0

    def reserve_request(self) -> bool:
        """Count one outbound request about to be sent; False, counting nothing, when none is left."""
        if self.exhausted():
            return False
        self._requests_made += 1
        return True

    def attempt_timeout(self, limit: float) -> float:
        """The time one attempt may take: its own limit, cut to what is left of the operation."""
        return min(limit, self.remaining_seconds())

    async def pause(self, seconds: float) -> bool:
        """Wait `seconds` and return True, or return False at once when the wait would reach the deadline."""
        if seconds >= self.remaining_seconds():
            return False
        if seconds > 0:
            await self._sleep(seconds)
        return True


_current: ContextVar[AiOperation | None] = ContextVar("ai_operation", default=None)


def current_ai_operation() -> AiOperation | None:
    return _current.get()


@contextmanager
def ai_operation(
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_requests: int = DEFAULT_MAX_REQUESTS,
    clock: Clock = time.monotonic,
    sleep: Sleep = asyncio.sleep,
) -> Iterator[AiOperation]:
    """Start an operation with these limits, or join the one running in this context unchanged."""
    if timeout_seconds <= 0 or max_requests < 1:
        raise ValueError("an AI operation needs a positive timeout and at least one request")
    running = _current.get()
    if running is not None:
        yield running
        return
    operation = AiOperation(
        deadline=clock() + timeout_seconds, max_requests=max_requests, clock=clock, sleep=sleep
    )
    token = _current.set(operation)
    try:
        yield operation
    finally:
        _current.reset(token)
