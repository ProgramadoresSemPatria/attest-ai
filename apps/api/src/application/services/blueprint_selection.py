"""Which Blueprints fill a challenge, one drawn for each part, and the filled part's shape (BR-002)."""

from collections.abc import Iterable
from random import Random

from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, SqlPartContent
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.policies.challenge_shape import (
    MIN_HIDDEN_CHECKS_PER_PART,
    PARTS_PER_TRACK,
    PREPARED_QUESTIONS_PER_PART,
)
from src.domain.value_objects.track import Track


def fill_part(blueprint: Blueprint, seed: int) -> ChallengePart:
    """Fill a Blueprint from the seed; the same seed gives the same part.

    Only the shape is checked here: that the expected solution passes and the starter code does not
    solve the part takes the executor, so the caller checks it before the challenge is shown.
    """
    part = blueprint.fill(Random(f"{seed}:{blueprint.blueprint_id}"))  # noqa: S311
    content = part.content
    hidden = content.hidden_datasets if isinstance(content, SqlPartContent) else content.hidden_tests
    if len(hidden) < MIN_HIDDEN_CHECKS_PER_PART:
        raise InvalidFilledPart(
            f"blueprint {blueprint.blueprint_id!r} needs {MIN_HIDDEN_CHECKS_PER_PART} hidden checks or more"
        )
    if len(part.prepared_questions) != PREPARED_QUESTIONS_PER_PART:
        raise InvalidFilledPart(
            f"blueprint {blueprint.blueprint_id!r} needs {PREPARED_QUESTIONS_PER_PART} prepared questions"
        )
    return part


def select_blueprints(catalog: Iterable[Blueprint], track: Track, seed: int) -> tuple[Blueprint, ...]:
    """One Blueprint per part, each part drawn on its own from the seed."""
    candidates = [b for b in catalog if b.track is track]
    chosen = []
    for part in range(1, PARTS_PER_TRACK[track] + 1):
        options = [b for b in candidates if b.part == part]
        if not options:
            raise BlueprintCatalogError(f"track {track.value!r} has no blueprint for part {part}")
        chosen.append(Random(f"{seed}:{part}").choice(options))  # noqa: S311
    return tuple(chosen)
