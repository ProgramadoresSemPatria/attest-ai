from datetime import date
from decimal import Decimal

from src.domain.policies.result_comparator import results_match

EXPECTED = [(1, "ana", 10.5), (2, "bia", None), (3, "caio", 7)]


def test_br004_same_rows_in_another_order_pass_a_part_without_order() -> None:
    assert results_match(list(reversed(EXPECTED)), EXPECTED, ordered=False)


def test_br004_same_rows_in_another_order_fail_a_part_with_order() -> None:
    assert not results_match(list(reversed(EXPECTED)), EXPECTED, ordered=True)
    assert results_match(EXPECTED, EXPECTED, ordered=True)


def test_br004_decimals_within_tolerance_are_equal() -> None:
    assert results_match([(10.000001,)], [(10.0,)], ordered=True)
    assert results_match([(Decimal("10.000001"),)], [(10,)], ordered=True)
    assert not results_match([(10,)], [(11,)], ordered=True)


def test_br004_null_equals_null_but_not_a_value() -> None:
    assert results_match([(None,)], [(None,)], ordered=True)
    assert not results_match([(None,)], [(0,)], ordered=True)
    assert not results_match([("",)], [(None,)], ordered=False)


def test_br004_row_count_and_duplicates_count() -> None:
    assert not results_match([(1,), (1,)], [(1,)], ordered=False)
    assert not results_match([(1,), (1,), (2,)], [(1,), (2,), (2,)], ordered=False)
    assert not results_match([], [(1,)], ordered=False)


def test_br004_column_count_counts_but_names_are_not_compared() -> None:
    assert not results_match([(1, "ana")], [(1,)], ordered=True)


def test_br004_values_of_other_types_compare_exactly() -> None:
    assert results_match([(date(2026, 1, 1), True)], [(date(2026, 1, 1), True)], ordered=True)
    assert not results_match([(True,)], [(1,)], ordered=True)
    assert not results_match([("10",)], [(10,)], ordered=True)
