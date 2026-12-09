import asyncio
import time
from pathlib import Path

import pytest

from src.application.ports.execution import ExecutionFailed, ExecutionResult
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor, child_environment

SETUP = "CREATE TABLE orders AS SELECT * FROM (VALUES (1, 'ana', 10.5), (2, 'bia', NULL)) v(id, name, total)"


def executor(**overrides: float) -> DuckDbExecutor:
    settings: dict[str, float] = {
        "timeout_seconds": 10,
        "memory_mb": 256,
        "max_rows": 1000,
        "max_concurrent": 2,
    }
    settings.update(overrides)
    return DuckDbExecutor(
        timeout_seconds=settings["timeout_seconds"],
        memory_mb=int(settings["memory_mb"]),
        max_rows=int(settings["max_rows"]),
        max_concurrent=int(settings["max_concurrent"]),
    )


def run(query: str, setup: str = SETUP, **overrides: float) -> ExecutionResult:
    return asyncio.run(executor(**overrides).run(setup, query))


def test_returns_the_rows_of_the_query_on_the_challenge_data() -> None:
    result = run("SELECT id, name, total FROM orders ORDER BY id")
    assert result.rows == ((1, "ana", 10.5), (2, "bia", None))
    assert result.truncated is False


def test_rows_beyond_the_cap_are_cut_and_flagged() -> None:
    result = run("SELECT * FROM range(10)", max_rows=3)
    assert len(result.rows) == 3
    assert result.truncated is True


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM read_csv('pyproject.toml')",
        "SELECT * FROM read_csv('https://example.com/data.csv')",
        "ATTACH 'stolen.db'",
        "COPY orders TO 'leak.csv'",
        "INSTALL httpfs",
    ],
)
def test_br003_file_and_network_access_is_refused_without_server_detail(query: str) -> None:
    with pytest.raises(ExecutionFailed) as refused:
        run(query)
    message = str(refused.value)
    assert "attest-ai-api" not in message
    assert str(Path.cwd()) not in message
    assert str(Path.home()) not in message
    assert not Path("stolen.db").exists() and not Path("leak.csv").exists()


@pytest.mark.parametrize(
    "query", ["SET enable_external_access = true", "SET memory_limit = '64GB'", "SET threads = 64"]
)
def test_br003_the_query_cannot_change_the_limits(query: str) -> None:
    with pytest.raises(ExecutionFailed, match="locked"):
        run(query)


def test_br003_a_query_past_the_time_limit_is_killed() -> None:
    started = time.monotonic()
    with pytest.raises(ExecutionFailed, match="time limit exceeded"):
        run("SELECT count(*) FROM range(1000000000000) a, range(1000) b", timeout_seconds=2)
    assert time.monotonic() - started < 6


def test_br003_two_executions_never_see_each_other_data() -> None:
    run("CREATE TABLE secret AS SELECT 42 AS answer", setup="")
    with pytest.raises(ExecutionFailed):
        run("SELECT * FROM secret", setup="")


def test_br003_the_child_gets_no_secret_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "server-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://server")
    env = child_environment()
    assert set(env) <= {"SYSTEMROOT"}
    assert "server-secret" not in env.values()


def test_a_sql_error_reaches_the_candidate() -> None:
    with pytest.raises(ExecutionFailed, match="missing_table"):
        run("SELECT * FROM missing_table")


def test_runs_above_the_concurrency_cap_wait_for_a_slot() -> None:
    async def both() -> float:
        one = executor(max_concurrent=1, timeout_seconds=1.5)
        started = time.monotonic()
        query = "SELECT count(*) FROM range(1000000000000) a, range(1000) b"
        results = await asyncio.gather(one.run("", query), one.run("", query), return_exceptions=True)
        assert all(isinstance(r, ExecutionFailed) for r in results)
        return time.monotonic() - started

    one_timeout = 1.5
    assert asyncio.run(both()) >= 2 * one_timeout
