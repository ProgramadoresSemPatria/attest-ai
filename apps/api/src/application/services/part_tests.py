"""Runs the visible and hidden tests of any part on a candidate's code (BR-004): the one entry for a caller.

An SQL part runs in DuckDB (ADR 0002); a Python or TypeScript part runs in the sandbox (ADR 0011).
"""

import asyncio
from dataclasses import dataclass, replace

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    PythonPartContent,
    SourceFile,
    SqlPartContent,
    TypeScriptPartContent,
)
from src.application.ports.execution import (
    CodeExecutor,
    CodeResult,
    ExecutionBusy,
    ExecutionFailed,
    ExecutionFailure,
    Row,
    SqlExecutor,
)
from src.application.services.sql_part_tests import ChallengeDefect, PartTestResults, run_sql_part_tests
from src.domain.entities.report import PartResult
from src.domain.policies.result_comparator import results_match
from src.domain.policies.score import is_solved

VISIBLE_ROW_CAP = 100


@dataclass(frozen=True, slots=True)
class VisiblePartRun:
    """What `POST /challenge/execute` shows back (BR-019): never a hidden dataset or test."""

    visible_pass: bool
    error: str | None = None
    rows: tuple[Row, ...] | None = None
    truncated: bool = False


async def run_part_tests(
    sql: SqlExecutor, sandbox: CodeExecutor | None, part: ChallengePart, code: str
) -> PartTestResults:
    """Run every test of `part` on `code`.

    Raises `ChallengeDefect`, or `ExecutionBusy` when nothing was decided: no free slot, no answer from the
    sandbox, or no sandbox configured (`sandbox` is None). The whole call can then be made again.
    """
    if isinstance(part.content, SqlPartContent):
        return await run_sql_part_tests(sql, part, code)
    if sandbox is None:
        raise ExecutionBusy
    result = await _run(sandbox, part.content, code)
    failed = replace(
        part.content,
        visible_tests=_failed(part.content.visible_tests, result.visible),
        hidden_tests=_failed(part.content.hidden_tests, result.hidden),
    )
    if failed.visible_tests or failed.hidden_tests:
        # In a sandbox of its own, so nothing the candidate's code left behind can make the answer key fail.
        key = await _run(sandbox, failed, part.expected_solution)
        if not all((*key.visible, *key.hidden)):
            raise ChallengeDefect("the expected solution fails a test")
    return PartTestResults(
        visible_pass=not failed.visible_tests,
        hidden_failed=len(failed.hidden_tests),
        hidden_total=len(part.content.hidden_tests),
        visible_error=result.visible_output or None,
    )


async def _run(
    sandbox: CodeExecutor, content: PythonPartContent | TypeScriptPartContent, code: str
) -> CodeResult:
    try:
        return await sandbox.run(content, code)
    except ExecutionFailed as error:
        raise ChallengeDefect(f"the test files did not run: {error.reason}") from None


def _failed(tests: tuple[SourceFile, ...], passed: tuple[bool, ...]) -> tuple[SourceFile, ...]:
    return tuple(test for test, ok in zip(tests, passed, strict=True) if not ok)


async def run_visible_part_tests(
    sql: SqlExecutor, sandbox: CodeExecutor | None, part: ChallengePart, code: str
) -> VisiblePartRun:
    """Run `code` against the visible data or tests only (BR-019)."""
    if isinstance(part.content, SqlPartContent):
        return await _run_visible_sql(sql, part, part.content, code)
    if sandbox is None:
        raise ExecutionBusy
    shown = await _run(sandbox, replace(part.content, hidden_tests=()), code)
    return VisiblePartRun(visible_pass=all(shown.visible), error=shown.visible_output or None)


async def _run_visible_sql(
    sql: SqlExecutor, part: ChallengePart, content: SqlPartContent, code: str
) -> VisiblePartRun:
    try:
        expected = await sql.run(content.visible_tables, part.expected_solution)
    except ExecutionFailed as error:
        raise ChallengeDefect(f"the expected solution failed: {error.reason}") from None
    if expected.truncated:
        raise ChallengeDefect("the expected solution gives more rows than the cap")
    try:
        actual = await sql.run(content.visible_tables, code)
    except ExecutionFailed as error:
        if error.reason is ExecutionFailure.DATASET:
            raise ChallengeDefect("the tables did not load") from None
        return VisiblePartRun(visible_pass=False, error=str(error))
    passed = not actual.truncated and results_match(
        actual.rows, expected.rows, ordered=content.row_order_matters
    )
    return VisiblePartRun(
        visible_pass=passed,
        rows=actual.rows[:VISIBLE_ROW_CAP],
        truncated=actual.truncated or len(actual.rows) > VISIBLE_ROW_CAP,
    )


async def verify_challenge(
    sql: SqlExecutor, sandbox: CodeExecutor | None, challenge: GeneratedChallenge
) -> None:
    """Confirm every part's expected solution passes and no starter code already solves its part (BR-002)."""
    await asyncio.gather(*(verify_part(sql, sandbox, part) for part in challenge.parts))


async def verify_part(sql: SqlExecutor, sandbox: CodeExecutor | None, part: ChallengePart) -> None:
    if isinstance(part.content, SqlPartContent):
        sql_starter = await run_sql_part_tests(sql, part, part.starter_code)
        passed_hidden = sql_starter.hidden_total - sql_starter.hidden_failed
        if is_solved(PartResult(hidden_passed=passed_hidden, hidden_total=sql_starter.hidden_total)):
            raise ChallengeDefect("the starter code already solves the part")
        return
    if sandbox is None:
        raise ExecutionBusy
    expected, starter = await asyncio.gather(
        _run(sandbox, part.content, part.expected_solution),
        _run(sandbox, part.content, part.starter_code),
    )
    if not all((*expected.visible, *expected.hidden)):
        raise ChallengeDefect("the expected solution fails a test")
    if is_solved(PartResult(hidden_passed=sum(starter.hidden), hidden_total=len(part.content.hidden_tests))):
        raise ChallengeDefect("the starter code already solves the part")
