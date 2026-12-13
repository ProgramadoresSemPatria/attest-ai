"""How long a route may spend on the AI, so its answer reaches the BFF before the BFF gives up.

The BFF aborts a call to FastAPI after 10 s (`REQUEST_TIMEOUT_MS` in the web's
`server/utils/fastapi/config.ts`) unless the route is one of the five below, and the AI operation's defaults
(60 s) are far longer. An interview step therefore runs its AI work inside `route_ai_operation()`: one
operation of `SYNC_AI_ROUTE_SECONDS`, which every provider request, retry, wait, regeneration and the fallback
share. The 2 s left before the BFF's limit are the response overhead: login, the per-IP limit, the guard's
Redis calls, the database and writing the answer. When the AI runs out of time the route answers 503 within
the BFF's limit, never a timeout the browser cannot tell apart from a dead API.

A route whose AI work does not fit in 8 s splits it into separate steps, each a call of its own that the
candidate can resume; it never raises this limit above what the BFF waits for.

The grade and the feedback have no stand-in (BR-018), so they get `grading_ai_operation()`: 60 s, enough to
give up on a stalled first provider (3 attempts of 15 s and the waits between them, 48 s) and still ask the
other one (ADR 0001). With 8 s, one slow attempt spent the whole operation and the fallback never ran. It
ends before the step lease does (90 s), so two requests never grade at once.

Three more routes do more than AI work. `POST /challenge/generate` (up to `AI_CHALLENGE_SECONDS`, 20 s, of AI,
then the check of every part's answer key, and of the Blueprints' when they stand in) runs outside these
operations, and `POST /challenge/submit` runs the tests outside them and only its first question inside the
8 s one. `POST /challenge/execute` (BR-019) calls no AI, but may wait for a slot, open a sandbox and run each
visible test for up to 15 s. The BFF waits longer for these five routes only (`LONG_REQUEST_TIMEOUTS_MS` in
the same web file).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from src.application.services.ai_operation import DEFAULT_MAX_REQUESTS, AiOperation, ai_operation

# The BFF's own limits, mirrored here: change both together.
BFF_REQUEST_TIMEOUT_SECONDS: Final = 10.0
BFF_GENERATE_TIMEOUT_SECONDS: Final = 150.0
BFF_EXECUTE_TIMEOUT_SECONDS: Final = 60.0
BFF_SUBMIT_TIMEOUT_SECONDS: Final = 60.0
BFF_GRADING_TIMEOUT_SECONDS: Final = 70.0
SYNC_AI_ROUTE_SECONDS: Final = 8.0
GRADING_AI_SECONDS: Final = 60.0


@contextmanager
def route_ai_operation(*, max_requests: int = DEFAULT_MAX_REQUESTS) -> Iterator[AiOperation]:
    """One synchronous route's AI operation: `SYNC_AI_ROUTE_SECONDS`, closed when its block ends."""
    with ai_operation(timeout_seconds=SYNC_AI_ROUTE_SECONDS, max_requests=max_requests) as operation:
        yield operation


@contextmanager
def grading_ai_operation(*, max_requests: int = DEFAULT_MAX_REQUESTS) -> Iterator[AiOperation]:
    """The AI operation of the grade or of the feedback: `GRADING_AI_SECONDS`, closed when its block ends."""
    with ai_operation(timeout_seconds=GRADING_AI_SECONDS, max_requests=max_requests) as operation:
        yield operation
