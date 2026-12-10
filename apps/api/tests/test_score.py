"""BR-007: technical score from the hidden tests and the part weights, final score and the pass rule."""

import pytest

from src.domain.entities.report import PartResult
from src.domain.exceptions.report import InvalidScoreInput
from src.domain.policies.score import grade
from src.domain.value_objects.track import Track

PASS = PartResult(hidden_passed=4, hidden_total=4)
FAIL = PartResult(hidden_passed=0, hidden_total=4)


def test_full_stack_parts_1_and_2_reasoning_and_independence_100_pass_with_80() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, FAIL], reasoning=100, independence=100)

    assert report.technical == 60
    assert report.final == 80
    assert report.passed


def test_full_stack_every_part_with_reasoning_40_scores_82_and_does_not_pass() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, PASS], reasoning=40, independence=100)

    assert report.final == 82
    assert not report.passed


def test_full_stack_only_part_1_with_90_and_90_scores_57_5_and_does_not_pass() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, FAIL, FAIL], reasoning=90, independence=90)

    assert report.final == 57.5
    assert not report.passed


@pytest.mark.parametrize("track", [Track.DATA_ENGINEER, Track.FULL_STACK_ENGINEER])
def test_one_hidden_test_failing_in_part_1_never_passes(track: Track) -> None:
    almost = PartResult(hidden_passed=3, hidden_total=4)
    others = [PASS] * (1 if track is Track.DATA_ENGINEER else 2)

    report = grade(track, [almost, *others], reasoning=100, independence=100)

    assert report.final >= 70
    assert not report.passed


def test_a_part_counts_the_share_of_its_hidden_tests() -> None:
    half = PartResult(hidden_passed=2, hidden_total=4)

    report = grade(Track.FULL_STACK_ENGINEER, [PASS, half, FAIL], reasoning=0, independence=0)

    assert report.technical == 42.5


def test_data_engineer_weighs_its_2_parts_40_and_60() -> None:
    report = grade(Track.DATA_ENGINEER, [PASS, FAIL], reasoning=0, independence=0)

    assert report.technical == 40


def test_final_70_with_reasoning_60_and_part_1_passing_is_the_lowest_pass() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, PASS], reasoning=60, independence=0)

    assert report.final == 68
    assert not report.passed
    assert grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, PASS], reasoning=60, independence=10).passed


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
