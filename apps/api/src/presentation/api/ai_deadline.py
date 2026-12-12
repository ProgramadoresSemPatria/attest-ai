"""How long a route may spend on the AI, so its answer reaches the BFF before the BFF gives up.

The BFF aborts every call to FastAPI after 10 s (`REQUEST_TIMEOUT_MS` in the web's
`server/utils/fastapi/config.ts`), and the AI operation's defaults (60 s) are far longer. A route that
answers with AI output therefore runs its AI work inside `route_ai_operation()`: one operation of
`SYNC_AI_ROUTE_SECONDS`, which every provider request, retry, wait, regeneration and the fallback share.
The 2 s left before the BFF's limit are the response overhead: login, the per-IP limit, the guard's Redis
calls, the database and writing the answer. When the AI runs out of time the route answers 503 within the
BFF's limit, never a timeout the browser cannot tell apart from a dead API.

A route whose AI work does not fit in 8 s splits it into separate steps, each a call of its own that the
candidate can resume; it never raises this limit above what the BFF waits for.

Two routes do more than AI work, and the BFF waits longer for them only (`LONG_REQUEST_TIMEOUTS_MS` in the
same web file): `POST /challenge/generate` (one AI generation of up to about 100 s, then the check of every
part's answer key in the sandbox) runs outside this operation, and `POST /challenge/submit` runs the tests
outside it and only its first question inside it.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from src.application.services.ai_operation import DEFAULT_MAX_REQUESTS, AiOperation, ai_operation

# The BFF's own limits, mirrored here: change both together.
BFF_REQUEST_TIMEOUT_SECONDS: Final = 10.0
BFF_GENERATE_TIMEOUT_SECONDS: Final = 150.0
BFF_SUBMIT_TIMEOUT_SECONDS: Final = 60.0
SYNC_AI_ROUTE_SECONDS: Final = 8.0


@contextmanager
def route_ai_operation(*, max_requests: int = DEFAULT_MAX_REQUESTS) -> Iterator[AiOperation]:
    """One synchronous route's AI operation: `SYNC_AI_ROUTE_SECONDS`, closed when its block ends."""
    with ai_operation(timeout_seconds=SYNC_AI_ROUTE_SECONDS, max_requests=max_requests) as operation:
        yield operation
