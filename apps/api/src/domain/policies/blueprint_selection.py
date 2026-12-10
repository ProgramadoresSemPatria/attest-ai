import hashlib
from collections.abc import Iterable, Mapping
from random import Random

from src.domain.entities.blueprint import Blueprint, FilledPart
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.value_objects.track import Track

PARTS_PER_TRACK: Mapping[Track, int] = {Track.DATA_ENGINEER: 2, Track.FULL_STACK_ENGINEER: 3}
MIN_PREPARED_QUESTIONS = 2
MAX_PREPARED_QUESTIONS = 3


def fill_part(blueprint: Blueprint, seed: str) -> FilledPart:
    """Fill a Blueprint from the seed; the same seed and version give the same part (BR-002)."""
    part = blueprint.fill(Random(f"{seed}:{blueprint.blueprint_id}:{blueprint.version}"))  # noqa: S311
    if not part.hidden_tests:
        raise InvalidFilledPart(f"blueprint {blueprint.blueprint_id!r} filled a part with no hidden test")
    if not MIN_PREPARED_QUESTIONS <= len(part.prepared_questions) <= MAX_PREPARED_QUESTIONS:
        raise InvalidFilledPart(f"blueprint {blueprint.blueprint_id!r} needs 2 to 3 prepared questions")
    return part


def select_blueprints(
    catalog: Iterable[Blueprint], track: Track, seen: Mapping[str, int], seed: str
) -> tuple[Blueprint, ...]:
    """Per part, the Blueprint this account has seen the fewest times; the seed breaks ties (BR-002)."""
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
