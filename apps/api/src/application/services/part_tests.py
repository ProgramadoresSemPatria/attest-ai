"""Runs the visible and hidden tests of any part on a candidate's code (BR-004): the one entry for a caller.

An SQL part runs in DuckDB (ADR 0002); a Python or TypeScript part runs in the sandbox (ADR 0011).
"""

from dataclasses import replace

from src.application.dto.challenge import (
    ChallengePart,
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
    SqlExecutor,
)
from src.application.services.sql_part_tests import ChallengeDefect, PartTestResults, run_sql_part_tests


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
