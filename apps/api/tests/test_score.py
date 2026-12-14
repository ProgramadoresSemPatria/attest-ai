"""BR-007: technical score from the hidden tests and the part weights, final score and the pass rule."""

import pytest

from src.domain.entities.report import PartResult
from src.domain.exceptions.report import InvalidScoreInput
from src.domain.policies.score import grade, is_solved, not_passed_reasons
from src.domain.value_objects.not_passed_reason import NotPassedReason
from src.domain.value_objects.track import Track

PASS = PartResult(hidden_passed=4, hidden_total=4)
FAIL = PartResult(hidden_passed=0, hidden_total=4)
ALMOST = PartResult(hidden_passed=3, hidden_total=4)


@pytest.mark.parametrize(
    ("parts", "reasoning", "independence", "reasons"),
    [
        ([PASS, PASS, PASS], 100, 100, ()),
        ([PASS, FAIL, FAIL], 100, 100, (NotPassedReason.FEW_SOLVED_PARTS,)),
        ([PASS, PASS, PASS], 59, 100, (NotPassedReason.LOW_REASONING,)),
        ([PASS, PASS, FAIL], 74, 74, (NotPassedReason.LOW_FINAL_SCORE,)),  # 69.8
        (
            [FAIL, FAIL, FAIL],
            0,
            0,
            (
                NotPassedReason.FEW_SOLVED_PARTS,
                NotPassedReason.LOW_REASONING,
                NotPassedReason.LOW_FINAL_SCORE,
            ),
        ),
    ],
)
def test_br007_a_grade_names_every_pass_rule_it_missed(
    parts: list[PartResult], reasoning: int, independence: int, reasons: tuple[NotPassedReason, ...]
) -> None:
    report = grade(Track.FULL_STACK_ENGINEER, parts, reasoning=reasoning, independence=independence)

    assert not_passed_reasons(Track.FULL_STACK_ENGINEER, parts, report) == reasons
    assert report.passed is (not reasons)


def test_full_stack_parts_1_and_2_with_75_and_75_pass() -> None:
    report = grade(Track.FULL_STACK_ENGINEER, [PASS, PASS, FAIL], reasoning=75, independence=75)

    assert report.technical == 60
    assert report.final == 70  # 70.5
    assert report.passed


def test_every_part_with_reasoning_59_does_not_pass() -> None:
    report = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=59, independence=100)

    assert report.final == 81  # 81.55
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
    assert (good.final, good.passed) == (69, False)  # 69.6


def test_one_hidden_test_failing_lowers_the_score_but_the_part_still_counts() -> None:
    data = grade(Track.DATA_ENGINEER, [ALMOST, ALMOST], reasoning=80, independence=75)
    full_stack = grade(Track.FULL_STACK_ENGINEER, [PASS, ALMOST, FAIL], reasoning=80, independence=80)

    assert (data.technical, data.final, data.passed) == (75, 77, True)
    assert (full_stack.technical, full_stack.final, full_stack.passed) == (51, 71, True)


@pytest.mark.parametrize(
    ("hidden_passed", "hidden_total", "solved"),
    [(4, 4, True), (3, 4, True), (2, 4, False), (4, 5, True), (3, 5, False), (6, 8, True), (5, 8, False)],
)
def test_a_part_is_solved_from_75_percent_of_its_hidden_tests(
    hidden_passed: int, hidden_total: int, solved: bool
) -> None:
    part = PartResult(hidden_passed=hidden_passed, hidden_total=hidden_total)

    assert is_solved(part) is solved
    assert grade(Track.DATA_ENGINEER, [part, FAIL], reasoning=100, independence=100).passed is solved


def test_two_half_solved_parts_do_not_pass() -> None:
    half = PartResult(hidden_passed=2, hidden_total=4)

    report = grade(Track.DATA_ENGINEER, [half, half], reasoning=100, independence=100)

    assert report.final >= 70
    assert not report.passed


def test_a_part_counts_the_share_of_its_hidden_tests() -> None:
    half = PartResult(hidden_passed=2, hidden_total=4)

    report = grade(Track.FULL_STACK_ENGINEER, [PASS, half, FAIL], reasoning=0, independence=0)

    assert report.technical == 42  # 42.5


def test_final_70_with_reasoning_60_is_the_lowest_pass() -> None:
    lowest = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=60, independence=52)
    below = grade(Track.DATA_ENGINEER, [PASS, PASS], reasoning=60, independence=51)

    assert (lowest.final, lowest.passed) == (70, True)
    assert (below.final, below.passed) == (69, False)  # 69.75: rounded down, never shown as 70


def test_the_pass_rule_reads_the_exact_score_not_the_shown_one() -> None:
    two_thirds = PartResult(hidden_passed=4, hidden_total=6)

    report = grade(Track.DATA_ENGINEER, [PASS, two_thirds], reasoning=60, independence=72)

    # Technical 83.33 gives a final of exactly 70; counted from the shown 83 it would be 69.9, not passed.
    assert (report.technical, report.final, report.passed) == (83, 70, True)


def test_every_score_is_a_whole_number_between_0_and_100() -> None:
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


def test_ai_engineer_has_2_equal_parts_and_needs_one_solved() -> None:
    one = grade(Track.AI_ENGINEER, [FAIL, PASS], reasoning=80, independence=80)
    none = grade(Track.AI_ENGINEER, [FAIL, FAIL], reasoning=100, independence=100)

    assert (one.technical, one.final, one.passed) == (50, 71, True)
    assert (none.final, none.passed) == (70, False)
    with pytest.raises(InvalidScoreInput):
        grade(Track.AI_ENGINEER, [PASS], reasoning=50, independence=50)
