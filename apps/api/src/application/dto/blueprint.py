from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from random import Random

from src.application.dto.challenge import ChallengePart
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class Blueprint:
    """Team-written code for one kind of part, used when no AI can write the challenge (BR-002, ADR 0001).

    `fill` fills its gaps and draws every varying value from the random source given. The part has the shape
    of an AI-written one, plus the points of a good answer to each prepared question (BR-018); none of it, the
    answer key included, leaves the server.
    """

    blueprint_id: str
    track: Track
    part: int
    fill: Callable[[Random], ChallengePart] = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class BlueprintCatalog:
    """Every Blueprint, and for each track the scenario its parts share.

    Parts are drawn on their own, so a statement never names what only the scenario or another part defines.
    """

    blueprints: tuple[Blueprint, ...]
    scenarios: Mapping[Track, Callable[[Random], str]] = field(repr=False)
