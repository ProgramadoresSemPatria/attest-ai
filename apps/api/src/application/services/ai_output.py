"""An AI answer used only after its Pydantic schema validates it (BR-007), with ADR 0001's retries.

It sits above the guard: an invalid answer is requested again but never reaches the circuit, which counts
only availability failures. A refusal (open circuit, spent budget, rejected request) is not retried: the
next attempt would be refused too and would only spend budget.

Every request runs in one AI operation (`ai_operation`): the retries here, each provider's HTTP requests and
the fallback to the next provider all share its deadline and request count. A caller that sets no limits
gets the defaults; a use case sets its own by opening the operation around the call. When the operation is
spent, no further attempt or provider is tried.

A request is made again after: an availability failure (after the backoff, or the provider's `Retry-After`
when it sent one and the wait fits in the operation), an unusable answer, an answer outside the schema
(strict validation), and an answer the caller's `check` rejects with `AiOutputRejected`. Any other exception
from `check` propagates at once. Logs name the exception class and the rejection reason only: never the
answer, which may echo candidate content.
"""

import logging
from collections.abc import Callable, Sequence

from pydantic import BaseModel, ValidationError

from src.application.ports.ai import AiInvalidOutput, AiOutputRejected, AiRefused, AiUnavailable, TextModel
from src.application.services.ai_operation import ai_operation

# Wait before each retry: at most 2 retries, each waiting longer (ADR 0001).
RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0)

type OutputCheck[T] = Callable[[T], None]
"""A semantic check on a schema-valid answer: return to accept it, raise `AiOutputRejected` to ask again."""

logger = logging.getLogger(__name__)


async def validated[T: BaseModel](
    model: TextModel,
    system: str,
    user: str,
    output: type[T],
    *,
    check: OutputCheck[T] | None = None,
) -> T:
    """Return the answer validated by `output` and accepted by `check`, else `AiUnavailable`: no stand-in.

    The same `system` and `user` prompts are sent on every attempt.
    """
    with ai_operation() as operation:
        retry_after: float | None = None
        for attempt, delay in enumerate((0.0, *RETRY_DELAYS)):
            if operation.exhausted():
                break
            if attempt and not await operation.pause(delay if retry_after is None else retry_after):
                break
            retry_after = None
            try:
                answer = output.model_validate_json(await model.complete(system, user), strict=True)
            except AiRefused:
                raise
            except AiUnavailable as err:
                retry_after = err.retry_after
                logger.warning("AI attempt discarded: %s", type(err).__name__)
                continue
            except (AiInvalidOutput, ValidationError) as err:
                # The class only: a validation error quotes the model's text, which may echo the candidate.
                logger.warning("AI attempt discarded: %s", type(err).__name__)
                continue
            if check is not None:
                try:
                    check(answer)
                except AiOutputRejected as rejected:
                    logger.warning("AI attempt discarded: AiOutputRejected reason=%s", rejected.reason)
                    continue
            return answer
    raise AiUnavailable("no valid answer after retries")


async def validated_any[T: BaseModel](
    models: Sequence[TextModel],
    system: str,
    user: str,
    output: type[T],
    *,
    check: OutputCheck[T] | None = None,
) -> T:
    """Ask each provider in order (the ADR 0001 fallback): the next only after the previous one failed.

    An open circuit or a spent budget skips a provider at once, with no wait; a spent AI operation stops the
    fallback. None valid: `AiUnavailable`.
    """
    with ai_operation() as operation:
        for model in models:
            if operation.exhausted():
                break
            try:
                return await validated(model, system, user, output, check=check)
            except AiUnavailable as err:
                logger.warning("AI provider gave no valid answer, trying the next: %s", type(err).__name__)
    raise AiUnavailable("no provider gave a valid answer")
