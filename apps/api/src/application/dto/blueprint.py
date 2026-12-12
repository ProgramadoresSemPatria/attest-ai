from collections.abc import Callable
from dataclasses import dataclass, field
from random import Random

from src.application.dto.challenge import ChallengePart
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class Blueprint:
    """Team-written code for one kind of part, used when no AI can write the challenge (BR-002, ADR 0001).

    `fill` fills its gaps and draws every varying value from the random source given. The part has the shape
    of an AI-written one: it holds its answer key and its prepared questions, which never leave the server.
    """

    blueprint_id: str
    track: Track
    part: int
    fill: Callable[[Random], ChallengePart] = field(repr=False, compare=False)
