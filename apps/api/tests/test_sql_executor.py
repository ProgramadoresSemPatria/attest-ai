"""BR-003 and ADR 0002: candidate SQL runs in a child process, locked, limited, and killed on time.

These run the real child (`python -I sql_child.py`) with DuckDB. The resource cases prove the operating-system
limits only on Linux and macOS: on Windows only the wall-clock kill applies (ADR 0002 amendment).
"""

import asyncio
import os
import sys
import time

import anyio
import pytest

from src.application.dto.challenge import (
    Dataset,
    ExecutionFailure,
    QueryFailed,
    QueryRows,
    SqlRun,
    TableColumn,
    TableData,
)
from src.application.ports.challenge import ExecutorBusy
from src.infrastructure.execution import sql_executor
from src.infrastructure.execution.sql_executor import SubprocessSqlExecutor
from tests.assessment_fakes import CORRECT_SOLUTION, EXPECTED_SOLUTION, HIDDEN, VISIBLE

pytestmark = pytest.mark.anyio

POSIX_LIMITS = pytest.mark.skipif(sys.platform == "win32", reason="operating-system limits are POSIX only")


DATASET: Dataset = (VISIBLE,)


async def run(
    candidate: str,
    *,
    datasets: tuple[Dataset, ...] = (DATASET,),
    expected: str = EXPECTED_SOLUTION,
    limit: float = 5.0,
) -> SqlRun:
    return await SubprocessSqlExecutor(max_concurrent=2).run(
        datasets=datasets, expected=expected, candidate=candidate, time_limit_seconds=limit
    )


def assert_stopped_or_limited(result: SqlRun) -> None:
    """Killed (time or operating-system limit) or refused by DuckDB's own memory cap: never rows."""
    if result.stopped is None:
        assert candidate_failure(result).kind is ExecutionFailure.RESOURCE_LIMIT
    else:
        assert result.stopped in {ExecutionFailure.TIME_LIMIT, ExecutionFailure.RESOURCE_LIMIT}
        assert result.cases == ()


def candidate_failure(result: SqlRun) -> QueryFailed:
    assert result.stopped is None
    [case] = result.cases
    assert isinstance(case.candidate, QueryFailed)
    return case.candidate


async def test_a_query_runs_on_each_dataset_with_the_expected_solution_beside_it() -> None:
    result = await run(CORRECT_SOLUTION, datasets=(DATASET, (HIDDEN,)))

    assert result.stopped is None
    visible, hidden = result.cases
    assert isinstance(visible.candidate, QueryRows)
    assert visible.candidate.columns == ("customer_id", "total")
    assert sorted(visible.candidate.rows) == [(1, 10.0), (2, 7.5)]
    assert isinstance(hidden.expected, QueryRows)
    assert hidden.expected.rows == ((3, 4.0),)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_text('/etc/hostname')",
        "SELECT * FROM 'https://example.com/data.csv'",
        "SELECT * FROM read_json('http://169.254.169.254/latest/meta-data')",
        "COPY shop_orders TO '/tmp/attest-exfiltrated.csv'",
        "ATTACH '/tmp/attest-other.db'",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SET enable_external_access = true",
        "SET lock_configuration = false",
        "SET memory_limit = '64GB'",
    ],
    ids=[
        "read-file",
        "read-text",
        "url",
        "metadata-url",
        "copy-out",
        "attach",
        "install",
        "load",
        "unlock-access",
        "unlock-config",
        "raise-memory",
    ],
)
async def test_br003_files_network_extensions_and_settings_are_refused_with_no_server_detail(
    query: str,
) -> None:
    failure = candidate_failure(await run(query))

    assert failure.kind is ExecutionFailure.FORBIDDEN
    assert failure.message is None  # DuckDB's own text names server paths and its version


async def test_br003_the_child_reads_no_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "parent-secret-value")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@db/attest")

    if os.name != "nt":
        assert sql_executor._child_environment() == {}
    result = await run("SELECT current_setting('home_directory') AS home")
    assert result.stopped is None
    assert "parent-secret-value" not in repr(result)
    failure = await run("SELECT getenv('SECRET_KEY')")
    assert isinstance(failure.cases[0].candidate, QueryFailed)


async def test_br003_a_sql_error_keeps_duckdbs_message_about_the_candidates_own_query() -> None:
    failure = candidate_failure(await run("SELECT no_such_column FROM shop_orders"))

    assert failure.kind is ExecutionFailure.SQL_ERROR
    assert failure.message is not None
    assert "no_such_column" in failure.message


async def test_br003_an_endless_recursive_query_is_killed_at_the_time_limit() -> None:
    endless = "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT count(*) FROM r"
    started = time.monotonic()

    assert_stopped_or_limited(await run(endless, limit=1.5))
    assert time.monotonic() - started < 4.0


@POSIX_LIMITS
async def test_br003_an_exploding_cross_join_is_stopped_and_never_passes() -> None:
    exploding = "SELECT sum(a.range * b.range) FROM range(100000000) a, range(100000000) b"

    assert_stopped_or_limited(await run(exploding, limit=2.0))


@POSIX_LIMITS
async def test_br003_a_query_past_the_memory_limit_fails_as_a_resource_limit() -> None:
    hungry = "SELECT list(repeat('x', 1000)) FROM range(10000000)"

    assert_stopped_or_limited(await run(hungry, limit=10.0))


async def test_br003_two_executions_never_see_each_others_data() -> None:
    first = await run("CREATE TABLE leaked AS SELECT 42 AS secret; SELECT * FROM leaked")
    second = await run("SELECT * FROM leaked")

    assert isinstance(first.cases[0].candidate, QueryRows)
    assert candidate_failure(second).kind is ExecutionFailure.SQL_ERROR


async def test_the_candidate_cannot_change_the_expected_solutions_data() -> None:
    # Each query gets its own copy of the dataset: deleting rows first changes nothing for the other.
    result = await run("DELETE FROM shop_orders; SELECT * FROM shop_orders")

    [case] = result.cases
    assert isinstance(case.expected, QueryRows)
    assert len(case.expected.rows) == 2


async def test_adr0002_a_full_executor_refuses_at_once_instead_of_queueing() -> None:
    executor = SubprocessSqlExecutor(max_concurrent=1)
    slow = "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT count(*) FROM r"
    running = asyncio.create_task(
        executor.run(datasets=(DATASET,), expected=EXPECTED_SOLUTION, candidate=slow, time_limit_seconds=1.0)
    )
    await asyncio.sleep(0.05)

    with pytest.raises(ExecutorBusy):
        await executor.run(
            datasets=(DATASET,), expected="SELECT 1", candidate="SELECT 1", time_limit_seconds=1
        )
    await running


def table(name: str, columns: dict[str, str], *rows: tuple[str | None, ...]) -> TableData:
    return TableData(
        name=name,
        columns=tuple(TableColumn(name=column, sql_type=kind) for column, kind in columns.items()),
        rows=rows,
    )


async def test_br003_tables_are_built_from_data_so_names_and_cells_never_run_as_sql() -> None:
    hostile = "x\"; COPY (SELECT 1) TO '/tmp/attest-name.csv'; --"
    dataset = (
        table(
            hostile,
            {'a"b': "VARCHAR", "n": "INTEGER", "d": "DATE"},
            ("'); DROP TABLE t; --", "7", "2026-01-31"),
            ("", None, None),
        ),
    )
    quoted = '"' + hostile.replace('"', '""') + '"'

    result = await run(
        f'SELECT "a""b", n, d FROM {quoted}',  # noqa: S608 (the test's own identifier, quoted)
        datasets=(dataset,),
        expected=f"SELECT count(*) FROM {quoted}",  # noqa: S608 (the test's own identifier, quoted)
    )

    [case] = result.cases
    assert isinstance(case.candidate, QueryRows)
    assert case.candidate.rows == (("'); DROP TABLE t; --", 7, "2026-01-31"), ("", None, None))
    assert isinstance(case.expected, QueryRows)
    assert case.expected.rows == ((2,),)
    assert not await anyio.Path("/tmp/attest-name.csv").exists()  # noqa: S108 (the path the name names)


@pytest.mark.parametrize(
    "dataset",
    [
        (table("t", {"n": "INTEGER"}, ("not a number",)),),
        (table("t", {"n": "INTEGER"}, ("",)),),
        (table("t", {"n": "INTEGER) ; SELECT 1; --"}, ("1",)),),
        (table("t", {"n": "INTEGER"}, ("1",)), table("t", {"m": "INTEGER"})),
    ],
    ids=["text-in-integer", "empty-integer", "unknown-type", "repeated-table"],
)
async def test_a_dataset_that_does_not_load_runs_no_query(dataset: Dataset) -> None:
    result = await run("SELECT 1", datasets=(dataset,), expected="SELECT 1")

    [case] = result.cases
    for outcome in (case.expected, case.candidate):
        assert isinstance(outcome, QueryFailed)
        assert outcome.kind is ExecutionFailure.INVALID_DATASET
        assert outcome.message is None


async def test_no_time_left_stops_the_run_before_starting_a_child() -> None:
    result = await run(CORRECT_SOLUTION, limit=0)
    assert result == SqlRun(cases=(), stopped=ExecutionFailure.TIME_LIMIT)


async def test_unreadable_child_output_is_a_stopped_run_never_a_pass() -> None:
    assert sql_executor._parse(b'{"cases": [{"expected": {"ok": true}}]}', 1).stopped is not None
    assert sql_executor._parse(b"not json", 1).stopped is ExecutionFailure.RESOURCE_LIMIT
