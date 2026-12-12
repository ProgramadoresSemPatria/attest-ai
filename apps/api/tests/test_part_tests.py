"""BR-004: the tests of a Python or TypeScript part, decided on the server from what the sandbox ran."""

import asyncio
from dataclasses import replace

import pytest

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    PythonPartContent,
    SourceFile,
    TypeScriptPartContent,
)
from src.application.ports.execution import CodeResult, ExecutionBusy, ExecutionFailed, ExecutionFailure
from src.application.services.part_tests import (
    VISIBLE_ROW_CAP,
    VisiblePartRun,
    run_part_tests,
    run_visible_part_tests,
    verify_challenge,
)
from src.application.services.sql_part_tests import ChallengeDefect, PartTestResults
from src.domain.value_objects.track import Track
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from tests.test_sql_part_tests import PART as SQL_PART

CONTENT = PythonPartContent(
    files=(),
    visible_tests=(SourceFile("test_shown.py", "shown"),),
    hidden_tests=tuple(SourceFile(f"test_{n}.py", f"secret {n}") for n in range(4)),
)
PART = ChallengePart(
    statement="Parse the answer.",
    starter_code="starter",
    expected_solution="expected",
    prepared_questions=("Why?", "What if?"),
    content=CONTENT,
)


def make_sql() -> DuckDbExecutor:
    return DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=100, max_concurrent=2)


class FakeSandbox:
    """Fails the test files named for the code it gets, and records every run."""

    def __init__(self, fails: dict[str, set[str]]) -> None:
        self.fails = fails
        self.runs: list[tuple[str, list[str]]] = []

    async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
        tests = [test.path for test in (*content.visible_tests, *content.hidden_tests)]
        self.runs.append((code, tests))
        failing = self.fails.get(code, set())
        visible = tuple(test.path not in failing for test in content.visible_tests)
        return CodeResult(
            visible=visible,
            hidden=tuple(test.path not in failing for test in content.hidden_tests),
            visible_output="" if all(visible) else "assert 1 == 2",
        )


def grade(sandbox: FakeSandbox, code: str = "mine", part: ChallengePart = PART) -> PartTestResults:
    return asyncio.run(run_part_tests(make_sql(), sandbox, part, code))


def test_br004_a_right_solution_passes_in_one_run() -> None:
    sandbox = FakeSandbox({})
    assert grade(sandbox) == PartTestResults(
        visible_pass=True, hidden_failed=0, hidden_total=4, visible_error=None
    )
    assert [code for code, _ in sandbox.runs] == ["mine"]


def test_br004_failed_files_are_counted_and_only_the_visible_output_is_shown() -> None:
    sandbox = FakeSandbox({"mine": {"test_shown.py", "test_1.py", "test_3.py"}})
    results = grade(sandbox)
    assert results == PartTestResults(
        visible_pass=False, hidden_failed=2, hidden_total=4, visible_error="assert 1 == 2"
    )
    assert "secret" not in repr(results)


def test_br004_the_expected_solution_is_checked_on_the_failed_files_only() -> None:
    sandbox = FakeSandbox({"mine": {"test_1.py"}})
    grade(sandbox)
    assert sandbox.runs[1:] == [("expected", ["test_1.py"])]


def test_br004_a_test_the_expected_solution_fails_is_a_defect_not_the_candidates_failure() -> None:
    sandbox = FakeSandbox({"mine": {"test_1.py"}, "expected": {"test_1.py"}})
    with pytest.raises(ChallengeDefect):
        grade(sandbox)


def test_a_typescript_part_runs_the_same_way() -> None:
    content = TypeScriptPartContent(
        files=(), visible_tests=CONTENT.visible_tests, hidden_tests=CONTENT.hidden_tests
    )
    assert grade(FakeSandbox({}), part=replace(PART, content=content)).passed


def test_an_sql_part_never_reaches_the_sandbox() -> None:
    sandbox = FakeSandbox({})
    assert grade(sandbox, SQL_PART.expected_solution, SQL_PART).passed
    assert sandbox.runs == []


def test_without_a_sandbox_nothing_is_decided_about_the_code() -> None:
    with pytest.raises(ExecutionBusy):
        asyncio.run(run_part_tests(make_sql(), None, PART, "mine"))


def test_test_files_that_do_not_load_are_a_defect() -> None:
    class Broken(FakeSandbox):
        async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
            raise ExecutionFailed(ExecutionFailure.DATASET, "the test files did not load")

    with pytest.raises(ChallengeDefect):
        grade(Broken({}))


def test_br019_visible_run_sends_no_hidden_tests_to_the_sandbox() -> None:
    sandbox = FakeSandbox({})
    shown = asyncio.run(run_visible_part_tests(make_sql(), sandbox, PART, "mine"))
    assert shown == VisiblePartRun(visible_pass=True)
    assert sandbox.runs == [("mine", ["test_shown.py"])]


def test_br019_visible_run_returns_the_visible_failure_output() -> None:
    sandbox = FakeSandbox({"mine": {"test_shown.py"}})
    shown = asyncio.run(run_visible_part_tests(make_sql(), sandbox, PART, "mine"))
    assert shown == VisiblePartRun(visible_pass=False, error="assert 1 == 2")


def test_br019_visible_sql_run_returns_capped_rows_and_errors() -> None:
    sql = make_sql()
    passed = asyncio.run(run_visible_part_tests(sql, None, SQL_PART, SQL_PART.expected_solution))
    assert passed.visible_pass is True
    assert passed.rows is not None
    assert passed.truncated is False

    many = asyncio.run(run_visible_part_tests(sql, None, SQL_PART, "SELECT range FROM range(105)"))
    assert many.visible_pass is False
    assert many.rows is not None
    assert len(many.rows) == VISIBLE_ROW_CAP
    assert many.truncated is True

    broken = asyncio.run(run_visible_part_tests(sql, None, SQL_PART, "SELECT FROM"))
    assert broken.visible_pass is False
    assert broken.error is not None
    assert broken.rows is None


def test_br002_verify_challenge_accepts_starter_under_75_percent_and_refuses_solved_or_broken() -> None:
    sql = make_sql()
    challenge = GeneratedChallenge(track=Track.AI_ENGINEER, seed=1, scenario="s", parts=(PART, PART))
    ok = FakeSandbox({"starter": {"test_0.py", "test_1.py"}})
    asyncio.run(verify_challenge(sql, ok, challenge))

    solved_starter = FakeSandbox({"starter": {"test_0.py"}})
    with pytest.raises(ChallengeDefect):
        asyncio.run(verify_challenge(sql, solved_starter, challenge))

    broken_key = FakeSandbox({"starter": {"test_0.py", "test_1.py"}, "expected": {"test_3.py"}})
    with pytest.raises(ChallengeDefect):
        asyncio.run(verify_challenge(sql, broken_key, challenge))


def test_br002_verify_challenge_checks_sql_parts_too() -> None:
    valid = GeneratedChallenge(track=Track.DATA_ENGINEER, seed=1, scenario="s", parts=(SQL_PART, SQL_PART))
    asyncio.run(verify_challenge(make_sql(), None, valid))

    solved = replace(SQL_PART, starter_code=SQL_PART.expected_solution)
    invalid = GeneratedChallenge(track=Track.DATA_ENGINEER, seed=1, scenario="s", parts=(solved, SQL_PART))
    with pytest.raises(ChallengeDefect):
        asyncio.run(verify_challenge(make_sql(), None, invalid))
