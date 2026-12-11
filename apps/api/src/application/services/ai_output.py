"""An AI answer used only after its Pydantic schema validates it (BR-007), with ADR 0001's retries.

It sits above the guard: an invalid answer is requested again but never reaches the circuit, which counts
only availability failures. A refusal (open circuit, spent budget, rejected request) is not retried: the
next attempt would be refused too and would only spend budget.
"""

import asyncio
import logging
from collections.abc import Sequence

from pydantic import BaseModel, ValidationError

from src.application.ports.ai import AiInvalidOutput, AiRefused, AiUnavailable, TextModel

# Wait before each retry: at most 2 retries, each waiting longer (ADR 0001).
RETRY_DELAYS: tuple[float, ...] = (1.0, 2.0)

logger = logging.getLogger(__name__)


async def validated[T: BaseModel](
    model: TextModel,
    system: str,
    user: str,
    output: type[T],
) -> T:
    """Return the answer validated by `output`; after the last retry raise `AiUnavailable`, no stand-in."""
    for delay in (0.0, *RETRY_DELAYS):
        if delay:
            await asyncio.sleep(delay)
        try:
            return output.model_validate_json(await model.complete(system, user))
        except AiRefused:
            raise
        except (AiUnavailable, AiInvalidOutput, ValidationError) as err:
            # The class only: a validation error quotes the model's text, which may echo candidate content.
            logger.warning("AI attempt discarded: %s", type(err).__name__)
    raise AiUnavailable("no valid answer after retries")


async def validated_any[T: BaseModel](
    models: Sequence[TextModel], system: str, user: str, output: type[T]
) -> T:
    """Ask each provider in order (the ADR 0001 fallback): the next only after the previous one failed.

    An open circuit or a spent budget skips a provider at once, with no wait. None valid: `AiUnavailable`.
    """
    for model in models:
        try:
            return await validated(model, system, user, output)
        except AiUnavailable as err:
            logger.warning("AI provider gave no valid answer, trying the next: %s", type(err).__name__)
    raise AiUnavailable("no provider gave a valid answer")
