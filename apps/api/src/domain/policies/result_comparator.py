"""Compares a query result with the expected one (BR-004): column names ignored, NULL equals NULL,
row order only when the part asks for it, and a small tolerance on numbers."""

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import TypeIs

type Row = Sequence[object]

_REL_TOL = 1e-6
_ABS_TOL = 1e-6
_SORT_DIGITS = 6


def _is_number(value: object) -> TypeIs[int | float | Decimal]:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def _cells_match(actual: object, expected: object) -> bool:
    if _is_number(actual) and _is_number(expected):
        return math.isclose(float(actual), float(expected), rel_tol=_REL_TOL, abs_tol=_ABS_TOL)
    if actual is None or expected is None:
        return actual is expected
    return type(actual) is type(expected) and actual == expected


def _rows_match(actual: Row, expected: Row) -> bool:
    return len(actual) == len(expected) and all(map(_cells_match, actual, expected, strict=True))


def _sort_key(row: Row) -> tuple[tuple[int, float, str], ...]:
    def cell(value: object) -> tuple[int, float, str]:
        if value is None:
            return (0, 0.0, "")
        if _is_number(value):
            return (1, round(float(value), _SORT_DIGITS), "")
        return (2, 0.0, f"{type(value).__name__}:{value}")

    return tuple(cell(value) for value in row)


def results_match(actual: Sequence[Row], expected: Sequence[Row], *, ordered: bool) -> bool:
    if len(actual) != len(expected):
        return False
    if not ordered:
        actual, expected = sorted(actual, key=_sort_key), sorted(expected, key=_sort_key)
    return all(map(_rows_match, actual, expected, strict=True))
