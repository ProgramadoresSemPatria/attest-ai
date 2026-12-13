"""The challenge from the AI, or from Blueprints when the AI gives none that holds (BR-002, ADR 0001)."""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable

from src.application.dto.blueprint import BlueprintCatalog
from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.ai import AiUnavailable
from src.application.ports.challenge import ChallengeGenerator
from src.application.ports.execution import ExecutionBusy
from src.application.services.blueprint_selection import fill_challenge
from src.application.services.sql_part_tests import ChallengeDefect
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.value_objects.track import Track

logger = logging.getLogger(__name__)


class BlueprintFallback:
    """A `ChallengeGenerator` whose challenges, written by the AI or filled, all passed `verify`.

    `ai` is None when no provider is on. `ai_seconds` is the whole time the AI has, both providers, retries
    and waits included; the check runs after it and is not counted.
    """

    def __init__(
        self,
        ai: ChallengeGenerator | None,
        *,
        catalog: BlueprintCatalog,
        verify: Callable[[GeneratedChallenge], Awaitable[None]],
        ai_seconds: float,
    ) -> None:
        self._ai = ai
        self._catalog = catalog
        self._verify = verify
        self._ai_seconds = ai_seconds

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """Refuses with SERVICE_UNAVAILABLE when no Blueprint can stand in, or nothing could be checked."""
        try:
            return await self._from_ai(track, assessment_id) or await self._from_blueprints(track)
        except ExecutionBusy:  # says nothing about the challenge, and a filled one needs a slot as well
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from None

    async def _from_ai(self, track: Track, assessment_id: str | None) -> GeneratedChallenge | None:
        if self._ai is None:
            return None
        try:
            async with asyncio.timeout(self._ai_seconds):
                challenge = await self._ai.generate_challenge(track, assessment_id=assessment_id)
            await self._verify(challenge)
        except (AiUnavailable, TimeoutError, ChallengeDefect) as error:
            # The class only: the message may quote the model's text.
            logger.warning("no AI challenge for %s, using Blueprints: %s", track.value, type(error).__name__)
            return None
        return challenge

    async def _from_blueprints(self, track: Track) -> GeneratedChallenge:
        seed = random.randint(10000, 99999)  # noqa: S311
        try:
            challenge = fill_challenge(self._catalog, track, seed)
            await self._verify(challenge)
        except (BlueprintCatalogError, InvalidFilledPart, ChallengeDefect) as error:
            # The message is the server's own text: no model wrote a filled challenge, and no data is in it.
            logger.error("no filled challenge for %s, seed %d: %s", track.value, seed, error)
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from None
        return challenge
