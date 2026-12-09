import asyncio
import json
import math
import os
import sys
from pathlib import Path

from src.application.ports.execution import ExecutionFailed, ExecutionResult

_RUNNER = Path(__file__).with_name("duckdb_runner.py")
_KEPT_VARIABLES = ("SYSTEMROOT",)


def child_environment() -> dict[str, str]:
    return {name: os.environ[name] for name in _KEPT_VARIABLES if name in os.environ}


class DuckDbExecutor:
    """BR-003, ADR 0002: each run is a child process with no environment, killed at the time limit."""

    def __init__(self, *, timeout_seconds: float, memory_mb: int, max_rows: int, max_concurrent: int) -> None:
        self._timeout = timeout_seconds
        self._memory_mb = memory_mb
        self._max_rows = max_rows
        self._slots = asyncio.Semaphore(max_concurrent)

    async def run(self, setup_sql: str, query: str) -> ExecutionResult:
        job = {
            "setup": setup_sql,
            "query": query,
            "max_rows": self._max_rows,
            "memory_mb": self._memory_mb,
            "cpu_seconds": math.ceil(self._timeout) + 1,
        }
        async with self._slots:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                str(_RUNNER),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=child_environment(),
            )
            try:
                communicating = process.communicate(json.dumps(job).encode())
                output, _ = await asyncio.wait_for(communicating, self._timeout)
            except TimeoutError:
                process.kill()
                await process.communicate()
                raise ExecutionFailed("time limit exceeded") from None
        try:
            answer = json.loads(output)
        except ValueError:
            raise ExecutionFailed("execution failed") from None
        if process.returncode != 0 or not isinstance(answer, dict):
            raise ExecutionFailed("execution failed")
        if "error" in answer:
            raise ExecutionFailed(str(answer["error"]))
        rows = tuple(tuple(row) for row in answer["rows"])
        return ExecutionResult(rows=rows, truncated=bool(answer["truncated"]))
