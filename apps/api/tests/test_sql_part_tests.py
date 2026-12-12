"""BR-004: the server runs the candidate's query and the expected solution, and compares them itself."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from src.application.dto.challenge import (
    ChallengePart,
    HiddenDataset,
    SourceFile,
    SqlPartContent,
    TableColumn,
    TableData,
    TypeScriptPartContent,
)
from src.application.ports.execution import (
    ExecutionBusy,
    ExecutionFailed,
    ExecutionFailure,
    ExecutionResult,
)
from src.application.services.sql_part_tests import ChallengeDefect, PartTestResults, run_sql_part_tests
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor

COLUMNS = (TableColumn("id", "INTEGER"), TableColumn("total", "DECIMAL(18,2)"))


def table(name: str, *rows: tuple[str | None, ...]) -> TableData:
    return TableData(name=name, columns=COLUMNS, rows=rows)


CONTENT = SqlPartContent(
    visible_tables=(table("orders", ("1", "10.00"), ("2", "20.00")), table("fees", ("1", "1.00"))),
    hidden_datasets=(
        HiddenDataset("null total", (table("orders", ("1", None), ("2", "5.00")),)),
        HiddenDataset("no orders", (table("orders"),)),
    ),
    row_order_matters=False,
)
EXPECTED = "SELECT sum(total) + (SELECT sum(total) FROM fees) AS total FROM orders"
PART = ChallengePart(
    statement="Total of the orders plus the fees.",
    starter_code="SELECT 1",
    expected_solution=EXPECTED,
    prepared_questions=("Why sum?", "What about NULL?"),
    content=CONTENT,
)


def grade(code: str, part: ChallengePart = PART) -> PartTestResults:
    executor = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=100, max_concurrent=2)
    return asyncio.run(run_sql_part_tests(executor, part, code))


def ordered(*, matters: bool) -> ChallengePart:
    return replace(
        PART,
        expected_solution="SELECT id FROM orders ORDER BY id",
        content=replace(CONTENT, row_order_matters=matters),
    )


def test_br004_a_correct_query_passes_whatever_its_column_is_called() -> None:
    results = grade("SELECT (SELECT sum(total) FROM orders) + (SELECT sum(total) FROM fees) AS anything")
    assert results == PartTestResults(visible_pass=True, hidden_failed=0, hidden_total=2, visible_error=None)
    assert results.passed


def test_br004_the_visible_answer_as_a_literal_fails_the_hidden_tests() -> None:
    results = grade("SELECT 31.00")
    assert results.visible_pass
    assert results.hidden_failed == 2
    assert not results.passed


def test_br004_row_order_counts_only_when_the_part_asks_for_it() -> None:
    descending = "SELECT id FROM orders ORDER BY id DESC"
    assert grade(descending, ordered(matters=False)).passed
    assert not grade(descending, ordered(matters=True)).passed
    assert grade("SELECT id FROM orders ORDER BY id ASC", ordered(matters=True)).passed


def test_br004_a_query_that_does_not_run_fails_every_test_and_shows_the_visible_error() -> None:
    results = grade("SELECT * FROM missing_table")
    assert not results.visible_pass
    assert results.hidden_failed == results.hidden_total == 2
    assert results.visible_error is not None
    assert "missing_table" in results.visible_error


def test_br002_an_error_on_a_hidden_dataset_never_carries_its_data() -> None:
    hidden = HiddenDataset("secret", (table("orders", ("424242", "1.00")),))
    part = replace(ordered(matters=False), content=replace(CONTENT, hidden_datasets=(hidden,)))
    # Right on the visible rows; on the hidden ones it raises an error whose text is the hidden id.
    results = grade(
        "SELECT CASE WHEN id > 100 THEN error(id::VARCHAR)::INTEGER ELSE id END FROM orders", part
    )
    assert results == PartTestResults(visible_pass=True, hidden_failed=1, hidden_total=1, visible_error=None)
    assert "424242" not in repr(results)


class FakeExecutor:
    """Answers the expected solution and the candidate's query from a script, in call order."""

    def __init__(self, *answers: ExecutionResult | Exception) -> None:
        self.answers = list(answers)

    async def run(self, tables: Sequence[TableData], query: str) -> ExecutionResult:
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


ROW = ExecutionResult(rows=((1,),), truncated=False)
CUT = ExecutionResult(rows=((1,),), truncated=True)
ONE_DATASET = replace(PART, content=replace(CONTENT, hidden_datasets=()))


def scripted(*answers: ExecutionResult | Exception) -> PartTestResults:
    return asyncio.run(run_sql_part_tests(FakeExecutor(*answers), ONE_DATASET, "SELECT 1"))


def test_a_cut_result_never_passes_even_when_its_rows_match() -> None:
    assert not scripted(ROW, CUT).passed


@pytest.mark.parametrize(
    "answers",
    [
        (ExecutionFailed(ExecutionFailure.QUERY, "boom"),),
        (ExecutionFailed(ExecutionFailure.TIME_LIMIT, "boom"),),
        (CUT,),
        (ROW, ExecutionFailed(ExecutionFailure.DATASET, "boom")),
    ],
)
def test_a_broken_challenge_is_a_defect_and_never_the_candidates_failure(
    answers: tuple[ExecutionResult | Exception, ...],
) -> None:
    with pytest.raises(ChallengeDefect):
        scripted(*answers)


def test_a_busy_executor_is_not_a_failed_part() -> None:
    with pytest.raises(ExecutionBusy):
        scripted(ROW, ExecutionBusy())


def test_a_typescript_part_is_refused() -> None:
    source = (SourceFile("a.test.ts", "x"),)
    part = replace(PART, content=TypeScriptPartContent(files=(), visible_tests=source, hidden_tests=source))
    with pytest.raises(TypeError):
        asyncio.run(run_sql_part_tests(FakeExecutor(), part, "SELECT 1"))
