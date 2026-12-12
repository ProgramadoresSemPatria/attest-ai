"""Starts one child process per execution and keeps its limits (BR-003, ADR 0002)."""

import asyncio
import json
import logging
import math
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from src.application.dto.challenge import TableData
from src.application.ports.execution import (
    ExecutionBusy,
    ExecutionFailed,
    ExecutionFailure,
    ExecutionResult,
)
from src.domain.policies.challenge_shape import SQL_COLUMN_TYPES

logger = logging.getLogger(__name__)

_RUNNER = Path(__file__).with_name("duckdb_runner.py")
# Python does not start on Windows without it; it holds no secret.
_KEPT_VARIABLES = ("SYSTEMROOT",)


class _Rows(BaseModel):
    rows: list[list[str | int | float | bool | None]]
    truncated: bool


class _Failure(BaseModel):
    reason: ExecutionFailure
    message: str


_ANSWER: TypeAdapter[_Rows | _Failure] = TypeAdapter(_Rows | _Failure)


def child_environment() -> dict[str, str]:
    return {name: os.environ[name] for name in _KEPT_VARIABLES if name in os.environ}


class DuckDbExecutor:
    """At most `max_concurrent` children at once; above that a run waits `slot_wait_seconds`, then is refused.

    The child runs under `subprocess.run` in a thread, not under asyncio's subprocess support, which the event
    loop of `fastapi dev` on Windows does not have.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float,
        memory_mb: int,
        max_rows: int,
        max_concurrent: int,
        slot_wait_seconds: float = 5,
        max_output_bytes: int = 1_000_000,
    ) -> None:
        self._timeout = timeout_seconds
        self._memory_mb = memory_mb
        self._max_rows = max_rows
        self._slot_wait = slot_wait_seconds
        self._max_output_bytes = max_output_bytes
        self._slots = asyncio.Semaphore(max_concurrent)

    async def run(self, tables: Sequence[TableData], query: str) -> ExecutionResult:
        job = self._job(tables, query)
        try:
            async with asyncio.timeout(self._slot_wait):
                await self._slots.acquire()
        except TimeoutError:
            raise ExecutionBusy from None
        # The slot is freed when the child ends, not when the caller stops waiting: a cancelled request would
        # otherwise leave its child running outside the cap.
        child = asyncio.create_task(asyncio.to_thread(self._run_child, job))
        child.add_done_callback(lambda _: self._slots.release())
        completed = await asyncio.shield(child)
        if completed is None:
            raise ExecutionFailed(ExecutionFailure.TIME_LIMIT, "time limit exceeded")
        return self._read(completed)

    def _job(self, tables: Sequence[TableData], query: str) -> bytes:
        # The type goes into the CREATE TABLE as text, so only the known ones pass.
        if any(column.sql_type not in SQL_COLUMN_TYPES for table in tables for column in table.columns):
            raise ExecutionFailed(ExecutionFailure.DATASET, "the tables did not load")
        return json.dumps(
            {
                "tables": [
                    {
                        "name": table.name,
                        "columns": [(column.name, column.sql_type) for column in table.columns],
                        "rows": table.rows,
                    }
                    for table in tables
                ],
                "query": query,
                "max_rows": self._max_rows,
                "max_output_bytes": self._max_output_bytes,
                "memory_mb": self._memory_mb,
                "cpu_seconds": math.ceil(self._timeout) + 1,
            }
        ).encode()

    def _run_child(self, job: bytes) -> subprocess.CompletedProcess[bytes] | None:
        """None when the child passed the time limit; `subprocess.run` has then killed it."""
        try:
            return subprocess.run(  # noqa: S603 (this interpreter and our own file; the query goes by stdin)
                [sys.executable, "-I", str(_RUNNER)],
                input=job,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=child_environment(),
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None

    def _read(self, completed: subprocess.CompletedProcess[bytes]) -> ExecutionResult:
        try:
            # A child killed halfway leaves no JSON, or a cut one.
            answer = _ANSWER.validate_json(completed.stdout)
        except ValidationError:
            # Killed by an operating-system limit, or broken: a failed execution either way (fail closed).
            logger.warning("SQL child gave no answer: exit code %s", completed.returncode)
            raise ExecutionFailed(ExecutionFailure.RESOURCE_LIMIT, "resource limit exceeded") from None
        if isinstance(answer, _Failure):
            raise ExecutionFailed(answer.reason, answer.message)
        return ExecutionResult(rows=tuple(tuple(row) for row in answer.rows), truncated=answer.truncated)
