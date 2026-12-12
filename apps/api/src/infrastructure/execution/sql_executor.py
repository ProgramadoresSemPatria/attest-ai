"""The isolated SQL executor (BR-003, ADR 0002 amendment): one child process per execution.

The API process never runs candidate SQL. Each execution starts `sql_child.py` with `python -I` (no user site,
no `PYTHON*` variables, no current folder on the path) and an environment with no variable of the API's in it,
so no database or Redis URL, AI key or `SECRET_KEY` reaches it. The datasets (tables as data, never SQL) and
the queries go in on stdin; the child lowers its own memory, CPU and file limits before any SQL, and the
parent kills it when the wall-clock limit passes. Each instance runs at most `max_concurrent` executions;
above that it refuses at once (`ExecutorBusy`), never queues.

What the child writes is parsed strictly: anything else, a crash or a kill counts as a stopped run, never as a
passing one.
"""

import asyncio
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.application.dto.challenge import (
    CaseRun,
    Cell,
    Dataset,
    ExecutionFailure,
    QueryFailed,
    QueryOutcome,
    QueryRows,
    SqlRun,
    TableData,
)
from src.application.ports.challenge import ExecutorBusy

logger = logging.getLogger(__name__)

CHILD = Path(__file__).with_name("sql_child.py")

# PoC values (ADR 0002): DuckDB's own memory cap per query, the rows compared per query, the CPU seconds the
# operating system allows the child, and the most bytes read back from it.
MEMORY_MB = 256
MAX_ROWS = 5000
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
# The child's environment: nothing of the API's. Windows cannot start Python without SYSTEMROOT.
_WINDOWS_KEEP = ("SYSTEMROOT",)


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class _Rows(_Strict):
    ok: Literal[True]
    columns: list[str]
    rows: list[list[Cell]]
    truncated: bool


class _Failed(_Strict):
    ok: Literal[False]
    kind: Literal["sql_error", "forbidden", "resource_limit", "invalid_dataset"]
    message: str | None


_Outcome = Annotated[_Rows | _Failed, Field(discriminator="ok")]


class _ChildOutput(_Strict):
    cases: list[dict[str, _Outcome]]


def _outcome(raw: _Rows | _Failed) -> QueryOutcome:
    if isinstance(raw, _Rows):
        return QueryRows(
            columns=tuple(raw.columns), rows=tuple(tuple(row) for row in raw.rows), truncated=raw.truncated
        )
    # Only a SQL error keeps DuckDB's message: the candidate needs it to fix the query.
    kind = ExecutionFailure(raw.kind)
    return QueryFailed(kind=kind, message=raw.message if kind is ExecutionFailure.SQL_ERROR else None)


def _child_environment() -> dict[str, str]:
    if os.name != "nt":
        return {}
    return {key: os.environ[key] for key in _WINDOWS_KEEP if key in os.environ}


class SubprocessSqlExecutor:
    def __init__(self, *, max_concurrent: int, python: str = sys.executable) -> None:
        if max_concurrent < 1:
            raise ValueError("the executor needs at least one slot")
        self._slots = asyncio.Semaphore(max_concurrent)
        self._python = python

    async def run(
        self, *, datasets: Sequence[Dataset], expected: str, candidate: str, time_limit_seconds: float
    ) -> SqlRun:
        if self._slots.locked():
            raise ExecutorBusy
        async with self._slots:
            return await self._run(datasets, expected, candidate, time_limit_seconds)

    async def _run(
        self, datasets: Sequence[Dataset], expected: str, candidate: str, time_limit_seconds: float
    ) -> SqlRun:
        if time_limit_seconds <= 0:
            return SqlRun(cases=(), stopped=ExecutionFailure.TIME_LIMIT)
        request = _request(datasets, expected, candidate, time_limit_seconds)
        process = await asyncio.create_subprocess_exec(
            self._python,
            "-I",
            str(CHILD),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=_child_environment(),
        )
        try:
            async with asyncio.timeout(time_limit_seconds):
                stdout, _ = await process.communicate(request)
        except TimeoutError:
            return SqlRun(cases=(), stopped=ExecutionFailure.TIME_LIMIT)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0 or len(stdout) > MAX_OUTPUT_BYTES:
            # Killed by the operating system's CPU or memory limit, or crashed: never a pass (ADR 0002).
            logger.warning("SQL execution stopped: exit code %s", process.returncode)
            return SqlRun(cases=(), stopped=ExecutionFailure.RESOURCE_LIMIT)
        return _parse(stdout, len(datasets))


def _request(datasets: Sequence[Dataset], expected: str, candidate: str, time_limit_seconds: float) -> bytes:
    payload = _Request(
        datasets=[[_table(table) for table in dataset] for dataset in datasets],
        queries={"expected": expected, "candidate": candidate},
        max_rows=MAX_ROWS,
        memory_mb=MEMORY_MB,
        # The operating system's CPU cap backs up the wall-clock kill; at least one second.
        cpu_seconds=max(1, int(time_limit_seconds) + 1),
    )
    return payload.model_dump_json().encode()


class _Column(_Strict):
    name: str
    sql_type: str


class _Table(_Strict):
    name: str
    columns: list[_Column]
    rows: list[list[str | None]]


def _table(table: TableData) -> _Table:
    return _Table(
        name=table.name,
        columns=[_Column(name=column.name, sql_type=column.sql_type) for column in table.columns],
        rows=[list(row) for row in table.rows],
    )


class _Request(_Strict):
    datasets: list[list[_Table]]
    queries: dict[str, str]
    max_rows: int
    memory_mb: int
    cpu_seconds: int


def _parse(stdout: bytes, dataset_count: int) -> SqlRun:
    try:
        output = _ChildOutput.model_validate_json(stdout)
    except ValidationError:
        logger.warning("SQL execution stopped: unreadable child output")
        return SqlRun(cases=(), stopped=ExecutionFailure.RESOURCE_LIMIT)
    if len(output.cases) != dataset_count or any(
        set(case) != {"expected", "candidate"} for case in output.cases
    ):
        logger.warning("SQL execution stopped: incomplete child output")
        return SqlRun(cases=(), stopped=ExecutionFailure.RESOURCE_LIMIT)
    return SqlRun(
        cases=tuple(
            CaseRun(expected=_outcome(case["expected"]), candidate=_outcome(case["candidate"]))
            for case in output.cases
        )
    )
