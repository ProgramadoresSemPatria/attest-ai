"""Runs one query in a fresh in-memory DuckDB (ADR 0002).

`DuckDbExecutor` starts this file with `python -I`, in a child process with no secret in its environment: it
imports nothing from the API, reads the job from stdin and writes its answer to stdout, both JSON.
"""

import json
import sys
from decimal import Decimal
from typing import TypedDict

import duckdb

_NO_ACCESS = "File and network access is not allowed."
_RESOURCE_LIMIT = "resource limit exceeded"
# Address space beyond DuckDB's own memory limit, for the interpreter, the library and the result rows.
_PROCESS_OVERHEAD_MB = 1024


class Table(TypedDict):
    name: str
    columns: list[tuple[str, str]]  # name and SQL type; the parent checked the type
    rows: list[list[str | None]]


class Job(TypedDict):
    tables: list[Table]
    query: str
    max_rows: int
    max_output_bytes: int
    memory_mb: int
    cpu_seconds: int


def _limit_process(job: Job) -> None:
    if sys.platform != "win32":
        import resource  # noqa: PLC0415 (Unix only)

        memory = (job["memory_mb"] + _PROCESS_OVERHEAD_MB) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (job["cpu_seconds"], job["cpu_seconds"]))


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _load(connection: duckdb.DuckDBPyConnection, table: Table) -> None:
    name = _quoted(table["name"])
    columns = ", ".join(f"{_quoted(column)} {sql_type}" for column, sql_type in table["columns"])
    connection.execute(f"CREATE TABLE {name} ({columns})")
    if table["rows"]:
        cells = ", ".join(f"CAST(? AS {sql_type})" for _, sql_type in table["columns"])
        connection.executemany(f"INSERT INTO {name} VALUES ({cells})", table["rows"])  # noqa: S608 (quoted names, checked types; cells are parameters)


def _cell(value: object) -> object:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


def _failure(reason: str, message: str) -> dict[str, object]:
    return {"reason": reason, "message": message}


def _run(job: Job) -> dict[str, object]:
    connection = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "memory_limit": f"{job['memory_mb']}MB",
            "temp_directory": "",  # never spill to disk
            "threads": 1,
            # For file and network reads, refused here: the default 32 reserve more than RLIMIT_AS allows.
            "async_threads": 0,
            "lock_configuration": True,
        },
    )
    try:
        for table in job["tables"]:
            _load(connection, table)
    except duckdb.Error:
        return _failure("dataset", "the tables did not load")
    max_rows = job["max_rows"]
    try:
        if not connection.extract_statements(job["query"]):
            return _failure("query", "The query has no statement.")
        rows = connection.execute(job["query"]).fetchmany(max_rows + 1)
    except duckdb.OutOfMemoryException:
        return _failure("resource_limit", _RESOURCE_LIMIT)
    except duckdb.PermissionException, duckdb.IOException:
        return _failure("query", _NO_ACCESS)
    except duckdb.Error as error:
        return _failure("query", str(error).split("\n", maxsplit=1)[0][:300])
    cells = [[_cell(value) for value in row] for row in rows[:max_rows]]
    return {"rows": cells, "truncated": len(rows) > max_rows}


def main() -> None:
    job: Job = json.load(sys.stdin)
    _limit_process(job)
    try:
        answer = json.dumps(_run(job))
        if len(answer) > job["max_output_bytes"]:  # ASCII, so characters are bytes
            answer = json.dumps(_failure("resource_limit", _RESOURCE_LIMIT))
    except MemoryError:
        answer = json.dumps(_failure("resource_limit", _RESOURCE_LIMIT))
    sys.stdout.write(answer)


if __name__ == "__main__":
    main()
