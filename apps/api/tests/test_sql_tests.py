"""BR-004: the server's test outcome, from its own execution only, and the result comparison rule."""

import pytest

from src.application.dto.challenge import CaseRun, Cell, ExecutionFailure, QueryFailed, QueryRows, SqlRun
from src.application.services.sql_tests import answer_key_runs, passed_tests, results_match


def rows(*values: tuple[Cell, ...], columns: int | None = None, truncated: bool = False) -> QueryRows:
    width = columns if columns is not None else (len(values[0]) if values else 1)
    return QueryRows(columns=tuple(f"c{i}" for i in range(width)), rows=values, truncated=truncated)


@pytest.mark.parametrize(
    ("expected", "candidate"),
    [
        (rows((1, 10.5), (2, 20.0)), rows((2, 20), (1, 10.5))),  # order ignored
        (rows((1, 0.30000000000000004)), rows((1, 0.3))),  # floating-point noise
        (rows((None, "a")), rows((None, "a"))),
        (rows(columns=2), rows(columns=2)),  # both empty
    ],
    ids=["order-and-int-float", "float-noise", "nulls-and-text", "both-empty"],
)
def test_results_that_match(expected: QueryRows, candidate: QueryRows) -> None:
    assert results_match(expected, candidate)


@pytest.mark.parametrize(
    ("expected", "candidate"),
    [
        (rows((1, 10)), rows((1, 10), (1, 10))),  # a duplicate row is a different multiset
        (rows((1, 10)), rows((1,))),  # fewer columns
        (rows(("1",)), rows((1,))),  # text is not a number
        (rows((True,)), rows((1,))),  # a boolean is not a number
        (rows((None,)), rows((0,))),  # NULL is not zero
        (rows((1,)), rows((1,), truncated=True)),  # an incomplete result never matches
        (rows((1, 10.5)), rows((1, 10.4))),
    ],
    ids=["duplicate", "columns", "text-vs-number", "bool-vs-number", "null-vs-zero", "truncated", "value"],
)
def test_results_that_do_not_match(expected: QueryRows, candidate: QueryRows) -> None:
    assert not results_match(expected, candidate)


def test_br004_only_the_datasets_the_candidate_matched_pass() -> None:
    run = SqlRun(
        cases=(
            CaseRun(expected=rows((1,)), candidate=rows((1,))),
            CaseRun(expected=rows((2,)), candidate=rows((3,))),
            CaseRun(expected=rows((2,)), candidate=QueryFailed(kind=ExecutionFailure.SQL_ERROR, message="x")),
        )
    )
    outcome = passed_tests(run, 3)
    assert (outcome.passed, outcome.total) == (1, 3)


def test_adr0002_a_stopped_run_passes_nothing() -> None:
    stopped = SqlRun(cases=(), stopped=ExecutionFailure.TIME_LIMIT)
    outcome = passed_tests(stopped, 2)
    assert (outcome.passed, outcome.total) == (0, 2)


def test_a_run_with_the_wrong_number_of_cases_passes_nothing() -> None:
    run = SqlRun(cases=(CaseRun(expected=rows((1,)), candidate=rows((1,))),))
    assert passed_tests(run, 2).passed == 0


def test_an_answer_key_must_give_complete_rows_everywhere_and_some_on_the_visible_dataset() -> None:
    good = SqlRun(
        cases=(CaseRun(expected=rows((1,)), candidate=rows()), CaseRun(expected=rows(), candidate=rows()))
    )
    assert answer_key_runs(good, 2)

    empty_visible = SqlRun(cases=(CaseRun(expected=rows(), candidate=rows()),))
    failing = SqlRun(
        cases=(CaseRun(expected=QueryFailed(kind=ExecutionFailure.SQL_ERROR), candidate=rows()),)
    )
    truncated = SqlRun(cases=(CaseRun(expected=rows((1,), truncated=True), candidate=rows()),))
    stopped = SqlRun(cases=(), stopped=ExecutionFailure.TIME_LIMIT)
    for run in (empty_visible, failing, truncated, stopped):
        assert not answer_key_runs(run, 1)
