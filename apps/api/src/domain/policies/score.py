from collections.abc import Mapping, Sequence
from fractions import Fraction
from math import floor

from src.domain.entities.report import PartResult, Report
from src.domain.exceptions.report import InvalidScoreInput
from src.domain.value_objects.track import Track

PART_WEIGHTS: Mapping[Track, tuple[int, ...]] = {
    Track.DATA_ENGINEER: (50, 50),
    Track.AI_ENGINEER: (50, 50),
    Track.FULL_STACK_ENGINEER: (25, 35, 40),
}
# The share of a part's hidden tests that solves it: one rare case failing lowers the technical score but does
# not undo the part.
SOLVED_SHARE = Fraction(3, 4)
# Solved parts, any of them, that an assessment needs to pass. Only 30% of the final score comes from tests:
# without this minimum, one part of three and a strong interview would pass in Full Stack.
MIN_SOLVED_PARTS: Mapping[Track, int] = {
    Track.DATA_ENGINEER: 1,
    Track.AI_ENGINEER: 1,
    Track.FULL_STACK_ENGINEER: 2,
}
TECHNICAL_WEIGHT = 30
REASONING_WEIGHT = 45
INDEPENDENCE_WEIGHT = 25
PASSING_FINAL = 70
PASSING_REASONING = 60


def grade(track: Track, parts: Sequence[PartResult], *, reasoning: int, independence: int) -> Report:
    """BR-007: the report of an assessment from its hidden test results and the validated AI scores.

    The pass rule reads the exact final score; the shown ones are rounded down, so a 69.9 never shows as 70.
    """
    weights = PART_WEIGHTS[track]
    if len(parts) != len(weights):
        raise InvalidScoreInput(f"track {track.value!r} expects {len(weights)} parts, got {len(parts)}")
    for name, score in (("reasoning", reasoning), ("independence", independence)):
        if not 0 <= score <= 100:
            raise InvalidScoreInput(f"{name} score outside 0 to 100")
    shares = [_share(part) for part in parts]
    technical = sum((share * weight for share, weight in zip(shares, weights, strict=True)), Fraction(0))
    weighted = (
        technical * TECHNICAL_WEIGHT + reasoning * REASONING_WEIGHT + independence * INDEPENDENCE_WEIGHT
    )
    final = weighted / 100
    passed = (
        final >= PASSING_FINAL
        and reasoning >= PASSING_REASONING
        and sum(is_solved(part) for part in parts) >= MIN_SOLVED_PARTS[track]
    )
    return Report(
        technical=floor(technical),
        reasoning=reasoning,
        independence=independence,
        final=floor(final),
        passed=passed,
    )


def is_solved(part: PartResult) -> bool:
    """BR-007: whether a part counts toward the minimum of solved parts. A starter code must not (BR-002)."""
    return _share(part) >= SOLVED_SHARE


def _share(part: PartResult) -> Fraction:
    if part.hidden_total < 1 or not 0 <= part.hidden_passed <= part.hidden_total:
        raise InvalidScoreInput("a part needs hidden tests and a passed count within them")
    return Fraction(part.hidden_passed, part.hidden_total)
