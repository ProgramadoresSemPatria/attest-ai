from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from random import Random

from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class FilledPart:
    """One part of a challenge, filled from a Blueprint and a seed (BR-002, ADR 0007).

    Files map a path to its content: SQL for Data Engineer, TypeScript for Full Stack. The hidden tests and
    the expected solution never leave the server, so they stay out of the repr.
    """

    statement: str
    visible_files: Mapping[str, str]
    visible_tests: Mapping[str, str]
    hidden_tests: Mapping[str, str] = field(repr=False)
    expected_solution: Mapping[str, str] = field(repr=False)
    prepared_questions: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Blueprint:
    """Team-written code for one kind of part; `fill` fills its gaps from the random source given (ADR 0007).

    `fill` must draw every varying value from that source and nothing else, so the same seed and version
    always fill the same part.
    """

    blueprint_id: str
    track: Track
    part: int
    version: int
    fill: Callable[[Random], FilledPart] = field(repr=False, compare=False)
