"""Which Blueprints fill a challenge, one drawn for each part, and the filled part's shape (BR-002)."""

import hashlib
from collections.abc import Iterable, Mapping
from random import Random

from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, SqlPartContent
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.policies.challenge_shape import PARTS_PER_TRACK, PREPARED_QUESTIONS_PER_PART
from src.domain.value_objects.track import Track


def fill_part(blueprint: Blueprint, seed: int) -> ChallengePart:
    """Fill a Blueprint from the seed; the same seed and version give the same part.

    Only the shape is checked here: that the expected solution passes and the starter code fails takes the
    executor, so the caller checks it before the challenge is shown.
    """
    part = blueprint.fill(Random(f"{seed}:{blueprint.blueprint_id}:{blueprint.version}"))  # noqa: S311
    content = part.content
    hidden = content.hidden_datasets if isinstance(content, SqlPartContent) else content.hidden_tests
    if not hidden:
        raise InvalidFilledPart(f"blueprint {blueprint.blueprint_id!r} filled a part with no hidden check")
    if len(part.prepared_questions) != PREPARED_QUESTIONS_PER_PART:
        raise InvalidFilledPart(
            f"blueprint {blueprint.blueprint_id!r} needs {PREPARED_QUESTIONS_PER_PART} prepared questions"
        )
    return part


def select_blueprints(
    catalog: Iterable[Blueprint], track: Track, seen: Mapping[str, int], seed: int
) -> tuple[Blueprint, ...]:
    """Per part, the Blueprint this account has seen the fewest times; the seed breaks ties.

    Each part is drawn on its own, so any Blueprint of part 1 can come with any of part 2. `seen` counts the
    account's earlier challenges by Blueprint id.
    """
    parts = PARTS_PER_TRACK.get(track)
    if parts is None:
        raise BlueprintCatalogError(f"track {track.value!r} has no parts defined")
    candidates = [b for b in catalog if b.track is track]

    def rank(blueprint: Blueprint) -> tuple[int, str]:
        tie_break = hashlib.sha256(f"{seed}:{blueprint.blueprint_id}".encode()).hexdigest()
        return seen.get(blueprint.blueprint_id, 0), tie_break

    chosen = []
    for part in range(1, parts + 1):
        options = [b for b in candidates if b.part == part]
        if not options:
            raise BlueprintCatalogError(f"track {track.value!r} has no blueprint for part {part}")
        chosen.append(min(options, key=rank))
    return tuple(chosen)
