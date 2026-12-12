"""How the server decides the tests of a SQL execution (BR-004): only from what it ran itself.

A test is one dataset of one part: the visible tables, and each hidden dataset (its tables replacing the
visible tables of the same name, the others kept). It passes when the candidate's query returns
the same result as the expected solution on that dataset, both run by the server in the same execution.

"The same result" is the comparison rule here, a mechanical one and not a score: the same number of columns,
and the same rows as a multiset. Column names and row order are ignored (an alias or an ORDER BY does not
fail a correct query), and numbers compare as values rounded to 6 decimal places (so 20, 20.0 and DECIMAL
20.00 match, and floating-point noise does not fail a correct average). An incomplete result (more rows than
the executor returns) never matches. A stopped run passes nothing (ADR 0002).
"""

from collections import Counter

from src.application.dto.challenge import Cell, Dataset, QueryRows, SqlPartContent, SqlRun
from src.application.dto.evaluation import TestOutcome

DECIMAL_PLACES = 6

type _Key = tuple[str, str | int | float | bool | None]


def _key(cell: Cell) -> _Key:
    # Tagged, so the text "1", the number 1 and the boolean true never compare equal.
    if cell is None:
        return ("null", None)
    if isinstance(cell, bool):
        return ("bool", cell)
    if isinstance(cell, int | float):
        rounded = round(float(cell), DECIMAL_PLACES)
        return ("number", int(rounded) if rounded.is_integer() else rounded)
    return ("text", cell)


def results_match(expected: QueryRows, candidate: QueryRows) -> bool:
    if expected.truncated or candidate.truncated or len(expected.columns) != len(candidate.columns):
        return False

    def multiset(result: QueryRows) -> Counter[tuple[_Key, ...]]:
        return Counter(tuple(_key(cell) for cell in row) for row in result.rows)

    return multiset(expected) == multiset(candidate)


def passed_tests(run: SqlRun, total: int) -> TestOutcome:
    """How many of the `total` datasets the candidate's query matched; none when the run was stopped."""
    if run.stopped is not None or len(run.cases) != total:
        return TestOutcome(passed=0, total=total)
    passed = sum(
        1
        for case in run.cases
        if isinstance(case.expected, QueryRows)
        and isinstance(case.candidate, QueryRows)
        and results_match(case.expected, case.candidate)
    )
    return TestOutcome(passed=passed, total=total)


def answer_key_runs(run: SqlRun, total: int) -> bool:
    """A generated challenge is usable only when its expected solution gives a complete result on every
    dataset, and a non-empty one on the visible dataset (an empty expected result proves nothing)."""
    if run.stopped is not None or len(run.cases) != total:
        return False
    for position, case in enumerate(run.cases):
        if not isinstance(case.expected, QueryRows) or case.expected.truncated:
            return False
        if position == 0 and not case.expected.rows:
            return False
    return True


def part_datasets(content: SqlPartContent) -> tuple[Dataset, ...]:
    """The datasets a part's queries run on: the visible tables first, then one per hidden dataset."""
    visible = content.visible_tables
    hidden = tuple(
        tuple(
            next((table for table in dataset.tables if table.name == shown.name), shown) for shown in visible
        )
        for dataset in content.hidden_datasets
    )
    return (visible, *hidden)
