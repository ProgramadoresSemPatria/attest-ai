"""BR-003 and ADR 0002: candidate SQL runs in a child process that reaches no file, network or secret.

The operating-system limits (`RLIMIT_AS`, `RLIMIT_CPU`) exist on Linux only, and DuckDB's own memory limit
stops these queries first: the memory case proves that one.
"""

import asyncio
import time
from pathlib import Path

import pytest

from src.application.dto.challenge import TableColumn, TableData
from src.application.ports.execution import ExecutionBusy, ExecutionFailed, ExecutionFailure, ExecutionResult
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor, child_environment

ORDERS = TableData(
    name="orders",
    columns=(
        TableColumn("id", "INTEGER"),
        TableColumn("customer", "VARCHAR"),
        TableColumn("total", "DECIMAL(18,2)"),
        TableColumn("paid", "BOOLEAN"),
        TableColumn("day", "DATE"),
    ),
    rows=(("1", "ana", "10.50", "true", "2026-01-31"), ("2", "", None, "false", None)),
)
ENDLESS = "SELECT count(*) FROM range(1000000000000) a, range(1000) b"


def executor(
    *,
    timeout_seconds: float = 10,
    memory_mb: int = 256,
    max_rows: int = 1000,
    max_concurrent: int = 2,
    slot_wait_seconds: float = 5,
    max_output_bytes: int = 1_000_000,
) -> DuckDbExecutor:
    return DuckDbExecutor(
        timeout_seconds=timeout_seconds,
        memory_mb=memory_mb,
        max_rows=max_rows,
        max_concurrent=max_concurrent,
        slot_wait_seconds=slot_wait_seconds,
        max_output_bytes=max_output_bytes,
    )


def run(
    query: str, tables: tuple[TableData, ...] = (ORDERS,), using: DuckDbExecutor | None = None
) -> ExecutionResult:
    return asyncio.run((using or executor()).run(tables, query))


def test_returns_the_rows_of_the_query_on_the_given_tables() -> None:
    result = run("SELECT * FROM orders ORDER BY id")
    assert result.rows == ((1, "ana", 10.5, True, "2026-01-31"), (2, "", None, False, None))
    assert result.truncated is False


def test_the_child_starts_none_of_the_async_threads_of_duckdb() -> None:
    """DuckDB starts 32 of them whatever `threads` says. On Linux their stacks and malloc arenas reserve about
    1.3 GB of address space, so `RLIMIT_AS` refused right queries at random."""
    assert run("SELECT current_setting('async_threads')::INTEGER").rows == ((0,),)


def test_an_empty_table_is_created_with_its_columns() -> None:
    empty = TableData(name="orders", columns=ORDERS.columns, rows=())
    assert run("SELECT count(*), max(total) FROM orders", (empty,)).rows == ((0, None),)


def test_table_and_column_names_are_quoted_never_run_as_sql() -> None:
    name = 'o"; DROP TABLE orders; --'
    odd = TableData(name=name, columns=(TableColumn('a "b"', "INTEGER"),), rows=(("7",),))
    assert run(
        'SELECT (SELECT count(*) FROM orders), * FROM "o""; DROP TABLE orders; --"', (ORDERS, odd)
    ).rows == ((2, 7),)


@pytest.mark.parametrize(
    "broken",
    [
        TableData(name="t", columns=(TableColumn("n", "INTEGER"),), rows=(("abc",),)),
        TableData(name="t", columns=(TableColumn("n", "INTEGER); DROP TABLE t; --"),), rows=()),
    ],
)
def test_tables_that_do_not_load_are_a_dataset_failure_not_a_query_one(broken: TableData) -> None:
    with pytest.raises(ExecutionFailed) as failed:
        run("SELECT 1", (broken,))
    assert failed.value.reason is ExecutionFailure.DATASET


def test_rows_beyond_the_cap_are_cut_and_flagged() -> None:
    result = run("SELECT * FROM range(10)", using=executor(max_rows=3))
    assert len(result.rows) == 3
    assert result.truncated is True


@pytest.mark.parametrize(
    "query",
    [
        "SELECT content FROM read_text('server.txt')",
        "SELECT content FROM read_text('/proc/self/environ')",
        "SELECT * FROM read_csv('server.txt')",
        "SELECT * FROM glob('*')",
        "SELECT * FROM read_csv('https://example.com/data.csv')",
        "ATTACH 'stolen.db'",
        "COPY orders TO 'leak.csv'",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT getenv('SECRET_KEY')",
    ],
)
def test_br003_files_network_environment_and_extensions_are_refused_without_server_detail(
    query: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A folder of its own: the file exists, so only the lock refuses it, and a leak stays in here.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "server.txt").write_text("server-file-content")
    monkeypatch.setenv("SECRET_KEY", "server-secret")
    with pytest.raises(ExecutionFailed) as refused:
        run(query)
    message = str(refused.value)
    assert refused.value.reason is ExecutionFailure.QUERY
    for detail in ("server-file-content", "server-secret", str(tmp_path), str(Path.home())):
        assert detail not in message
    assert [file.name for file in tmp_path.iterdir()] == ["server.txt"]


def test_br003_the_child_gets_no_secret_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "server-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://server")
    assert set(child_environment()) <= {"SYSTEMROOT"}


@pytest.mark.parametrize(
    "query",
    [
        "SET enable_external_access = true",
        "SET memory_limit = '64GB'",
        "SET threads = 64",
        "SET temp_directory = '.'",
    ],
)
def test_br003_the_query_cannot_change_the_limits(query: str) -> None:
    with pytest.raises(ExecutionFailed, match="locked"):
        run(query)


@pytest.mark.parametrize(
    "query",
    [
        ENDLESS,
        "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT count(*) FROM r",
    ],
)
def test_br003_a_query_past_the_time_limit_is_killed(query: str) -> None:
    started = time.monotonic()
    with pytest.raises(ExecutionFailed, match="time limit exceeded") as killed:
        run(query, using=executor(timeout_seconds=2))
    assert killed.value.reason is ExecutionFailure.TIME_LIMIT
    assert time.monotonic() - started < 6


@pytest.mark.parametrize(
    "query",
    [
        "SELECT list(a.range) FROM range(1000000000) a",  # memory
        "SELECT repeat('x', 5000000)",  # one cell above the output cap
    ],
)
def test_br003_a_query_past_the_memory_or_output_limit_is_refused(query: str) -> None:
    with pytest.raises(ExecutionFailed, match="resource limit exceeded") as refused:
        run(query)
    assert refused.value.reason is ExecutionFailure.RESOURCE_LIMIT


def test_br003_two_executions_never_see_each_other_data() -> None:
    run("CREATE TABLE secret AS SELECT 42 AS answer")
    with pytest.raises(ExecutionFailed, match="secret"):
        run("SELECT * FROM secret")


@pytest.mark.parametrize("query", ["", "-- only a comment"])
def test_an_empty_query_is_the_candidates_error(query: str) -> None:
    with pytest.raises(ExecutionFailed, match="no statement") as failed:
        run(query)
    assert failed.value.reason is ExecutionFailure.QUERY


def test_a_sql_error_reaches_the_candidate() -> None:
    with pytest.raises(ExecutionFailed, match="missing_table") as failed:
        run("SELECT * FROM missing_table")
    assert failed.value.reason is ExecutionFailure.QUERY


def test_adr0002_above_the_concurrency_cap_the_run_is_refused_after_a_bounded_wait() -> None:
    async def both() -> list[ExecutionResult | BaseException]:
        one = executor(max_concurrent=1, timeout_seconds=3, slot_wait_seconds=0.2)
        return await asyncio.gather(one.run((), ENDLESS), one.run((), "SELECT 1"), return_exceptions=True)

    first, second = asyncio.run(both())
    assert isinstance(first, ExecutionFailed)
    assert isinstance(second, ExecutionBusy)


def test_a_cancelled_run_keeps_its_slot_until_the_child_ends() -> None:
    async def scenario() -> None:
        one = executor(max_concurrent=1, timeout_seconds=2, slot_wait_seconds=0.2)
        abandoned = asyncio.create_task(one.run((), ENDLESS))
        await asyncio.sleep(0.5)
        abandoned.cancel()
        with pytest.raises(asyncio.CancelledError):
            await abandoned
        with pytest.raises(ExecutionBusy):
            await one.run((), "SELECT 1")
        await asyncio.sleep(2.5)
        assert (await one.run((), "SELECT 1")).rows == ((1,),)

    asyncio.run(scenario())


def test_the_api_keeps_answering_while_a_query_runs() -> None:
    async def ticks_during_a_run() -> int:
        run_task = asyncio.create_task(executor(timeout_seconds=1).run((), ENDLESS))
        ticks = 0
        while not run_task.done():
            await asyncio.sleep(0.02)
            ticks += 1
        with pytest.raises(ExecutionFailed):
            await run_task
        return ticks

    assert asyncio.run(ticks_during_a_run()) > 10


def test_runs_under_the_selector_loop_that_reload_uses_on_windows() -> None:
    # `fastapi dev` on Windows gives uvicorn a SelectorEventLoop, which cannot start asyncio subprocesses.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        assert runner.run(executor().run((), "SELECT 1")).rows == ((1,),)
