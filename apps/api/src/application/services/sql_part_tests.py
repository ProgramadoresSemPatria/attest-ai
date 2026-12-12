"""Runs the visible and hidden tests of an SQL part on a candidate's query (BR-004).

Each test is a dataset: the expected solution and the candidate's query run on it, each in its own isolated
execution (BR-003), and the server compares the two results.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from src.application.dto.challenge import ChallengePart, HiddenDataset, SqlPartContent, TableData
from src.application.ports.execution import ExecutionFailed, ExecutionFailure, SqlExecutor
from src.domain.policies.result_comparator import results_match


class ChallengeDefect(Exception):
    """The part cannot be tested: its data does not load, or its expected solution gives no whole result.

    The candidate neither passes nor fails because of it.
    """


@dataclass(frozen=True, slots=True)
class PartTestResults:
    """`visible_error` is the error of the query on the visible data, safe to show the candidate. For the
    hidden datasets there is only a count: an error there could quote the hidden data (BR-002)."""

    visible_pass: bool
    hidden_failed: int
    hidden_total: int
    visible_error: str | None

    @property
    def passed(self) -> bool:
        return self.visible_pass and self.hidden_failed == 0


async def run_sql_part_tests(executor: SqlExecutor, part: ChallengePart, code: str) -> PartTestResults:
    """Run every test of `part` on `code`, one after the other.

    Raises `ChallengeDefect`, or `ExecutionBusy` when an execution found no free slot: the whole call can then
    be made again.
    """
    content = part.content
    if not isinstance(content, SqlPartContent):
        raise TypeError("only an SQL part runs here")

    async def failure_on(tables: Sequence[TableData]) -> str | None:
        return await _failure(executor, tables, part.expected_solution, code, content.row_order_matters)

    visible_failure = await failure_on(content.visible_tables)
    hidden = [
        await failure_on(_with_hidden(content.visible_tables, data)) for data in content.hidden_datasets
    ]
    return PartTestResults(
        visible_pass=visible_failure is None,
        hidden_failed=sum(failure is not None for failure in hidden),
        hidden_total=len(hidden),
        visible_error=visible_failure or None,
    )


def _with_hidden(visible: Iterable[TableData], dataset: HiddenDataset) -> tuple[TableData, ...]:
    """The visible tables, with the ones the hidden dataset names replaced by its own."""
    replaced = {table.name: table for table in dataset.tables}
    return tuple(replaced.get(table.name, table) for table in visible)


async def _failure(
    executor: SqlExecutor, tables: Sequence[TableData], expected_solution: str, code: str, ordered: bool
) -> str | None:
    """None when `code` passes on `tables`; its error when it did not run, or "" for a wrong result."""
    try:
        expected = await executor.run(tables, expected_solution)
    except ExecutionFailed as error:
        raise ChallengeDefect(f"the expected solution failed: {error.reason}") from None
    if expected.truncated:
        raise ChallengeDefect("the expected solution gives more rows than the cap")
    try:
        actual = await executor.run(tables, code)
    except ExecutionFailed as error:
        if error.reason is ExecutionFailure.DATASET:
            raise ChallengeDefect("the tables did not load") from None
        return str(error)
    # A cut result is never compared: the rows that match may not be all of them.
    if actual.truncated or not results_match(actual.rows, expected.rows, ordered=ordered):
        return ""
    return None
