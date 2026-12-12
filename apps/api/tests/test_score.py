"""BR-007: technical score from the hidden tests and the part weights, final score and the pass rule."""

import pytest

from src.domain.entities.report import PartResult
from src.domain.exceptions.report import InvalidScoreInput
from src.domain.policies.score import grade
from src.domain.value_objects.track import Track

PASS = PartResult(hidden_passed=4, hidden_total=4)
FAIL = PartResult(hidden_passed=0, hidden_total=4)
ALMOST = PartResult(hidden_passed=3, hidden_total=4)


def test_full_stack_parts_1_and_2_with_75_and_75_pass_with_70_5() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, FAIL], reasoning=75, independence=75)

    assert report.technical == 60
    assert report.final == 70.5
    assert report.passed


def test_every_part_with_reasoning_59_scores_81_55_and_does_not_pass() -> None:
    report = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=59, independence=100)

    assert report.final == 81.55
    assert not report.passed


@pytest.mark.parametrize("parts", [[PASS, FAIL, FAIL], [FAIL, PASS, FAIL], [FAIL, FAIL, PASS]])
def test_full_stack_with_1_part_never_passes_even_with_a_perfect_interview(parts: list[PartResult]) -> None:
    report = grade(Track.FULL_STACK_ENGINEER, parts, reasoning=100, independence=100)

    assert report.final >= 70
    assert not report.passed


@pytest.mark.parametrize("parts", [[PASS, PASS, FAIL], [PASS, FAIL, PASS], [FAIL, PASS, PASS]])
def test_full_stack_passes_with_any_2_parts(parts: list[PartResult]) -> None:
    assert grade(Track.FULL_STACK_ENGINEER, parts, reasoning=75, independence=75).passed


@pytest.mark.parametrize("parts", [[PASS, FAIL], [FAIL, PASS]])
def test_data_engineer_passes_with_either_part_and_a_very_good_interview(parts: list[PartResult]) -> None:
    very_good = grade(Track.DATA_ENGINEER, parts, reasoning=80, independence=80)
    good = grade(Track.DATA_ENGINEER, parts, reasoning=78, independence=78)

    assert (very_good.technical, very_good.final, very_good.passed) == (50, 71, True)
    assert (good.final, good.passed) == (69.6, False)


@pytest.mark.parametrize(
    ("track", "parts"),
    [
        (Track.DATA_ENGINEER, [ALMOST, ALMOST]),
        (Track.FULL_STACK_ENGINEER, [PASS, ALMOST, ALMOST]),
    ],
)
def test_a_part_with_one_hidden_test_failing_is_not_solved(track: Track, parts: list[PartResult]) -> None:
    report = grade(track, parts, reasoning=100, independence=100)

    assert report.final >= 70
    assert not report.passed


def test_a_part_counts_the_share_of_its_hidden_tests() -> None:
    half = PartResult(hidden_passed=2, hidden_total=4)

    report = grade(Track.FULL_STACK_ENGINEER, [PASS, half, FAIL], reasoning=0, independence=0)

    assert report.technical == 42.5


def test_final_70_with_reasoning_60_is_the_lowest_pass() -> None:
    lowest = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=60, independence=52)
    below = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=60, independence=51)

    assert (lowest.final, lowest.passed) == (70, True)
    assert (below.final, below.passed) == (69.75, False)


def test_every_score_is_between_0_and_100() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, PASS], reasoning=100, independence=100)

    assert (report.technical, report.reasoning, report.independence, report.final) == (100, 100, 100, 100)


@pytest.mark.parametrize(
    ("parts", "reasoning", "independence"),
    [
        ([PASS, PASS], 50, 50),
        ([PASS, PASS, PASS], 101, 50),
        ([PASS, PASS, PASS], 50, -1),
        ([PASS, PASS, PartResult(hidden_passed=5, hidden_total=4)], 50, 50),
        ([PASS, PASS, PartResult(hidden_passed=0, hidden_total=0)], 50, 50),
    ],
)
def test_input_outside_the_rules_never_becomes_a_score(
    parts: list[PartResult], reasoning: int, independence: int
) -> None:
    with pytest.raises(InvalidScoreInput):
        grade(Track.FULL_STACK_ENGINEER, parts, reasoning=reasoning, independence=independence)


def test_a_track_without_part_weights_has_no_score() -> None:
    with pytest.raises(InvalidScoreInput):
        grade(Track.AI_ENGINEER, [PASS], reasoning=50, independence=50)
