"""The child process of one SQL execution (BR-003, ADR 0002 amendment). Run only by `sql_executor`.

Started as `python -I <this file>` with an environment that holds no secret: it imports nothing from the API
(only the standard library and DuckDB), never connects to PostgreSQL or Redis, and reads everything it needs
from stdin. Before any SQL runs it lowers its own operating-system limits (Linux and macOS; on Windows only
the parent's time-limit kill applies), and each query gets a new in-memory DuckDB database whose external
access, extension loading and spilling to disk are off and whose configuration is locked, so the SQL cannot
turn any of them back on.

Input (one JSON object): `datasets` (one per case, each a list of tables `{"name", "columns": [{"name",
"sql_type"}], "rows": [[text or null]]}`), `queries` (name to SQL), `max_rows`, `memory_mb`, `cpu_seconds`.
Tables are created from data, never from SQL text: quoted identifiers, a column type from `SQL_COLUMN_TYPES`
only, and every cell bound as a parameter and cast to its column's type. Output (one JSON object): `cases`,
one per dataset, each mapping a query name to `{"ok": true, "columns": [...], "rows": [[...]], "truncated":
bool}` or `{"ok": false, "kind": "sql_error" | "forbidden" | "resource_limit" | "invalid_dataset",
"message": str | null}`; a forbidden operation (a file, the network, an extension, the configuration)
carries no message, since DuckDB's names server paths and its own version, and neither does a dataset that
does not load. Each query runs on a fresh copy of its case: two queries, two cases or two executions never
see each other's data.
"""

import datetime
import decimal
import json
import sys
import uuid

import duckdb

MAX_CELL_CHARS = 1000
MAX_MESSAGE_CHARS = 500
_LOCKED = "the configuration has been locked"

type Cell = str | int | float | bool | None

# The same list as the API's `domain/policies/challenge_shape.py`, repeated: this file imports nothing of the
# API. A type outside it is refused, so no text from the dataset ever reaches the SQL as code.
SQL_COLUMN_TYPES = frozenset(
    ("INTEGER", "BIGINT", "DOUBLE", "DECIMAL(18,2)", "VARCHAR", "BOOLEAN", "DATE", "TIMESTAMP")
)


class InvalidDatasetError(Exception):
    """A table that cannot be created or a cell that does not cast to its column type."""


def _identifier(name: object) -> str:
    if not isinstance(name, str) or not name or "\x00" in name:
        raise InvalidDatasetError
    return '"' + name.replace('"', '""') + '"'


def _load(connection: duckdb.DuckDBPyConnection, tables: list[dict[str, object]]) -> None:
    for table in tables:
        columns = table["columns"]
        rows = table["rows"]
        if not isinstance(columns, list) or not columns or not isinstance(rows, list):
            raise InvalidDatasetError
        types: list[str] = []
        names: list[str] = []
        for column in columns:
            if not isinstance(column, dict) or column.get("sql_type") not in SQL_COLUMN_TYPES:
                raise InvalidDatasetError
            names.append(_identifier(column.get("name")))
            types.append(str(column["sql_type"]))
        name = _identifier(table["name"])
        try:
            connection.execute(
                f"CREATE TABLE {name} ({', '.join(f'{n} {t}' for n, t in zip(names, types, strict=True))})"
            )
            if rows:
                casts = ", ".join(f"CAST(? AS {t})" for t in types)
                connection.executemany(f"INSERT INTO {name} VALUES ({casts})", rows)  # noqa: S608
        except duckdb.Error as error:
            raise InvalidDatasetError from error


def _limit_resources(memory_mb: int, cpu_seconds: int) -> None:
    try:
        import resource  # noqa: PLC0415 (absent on Windows, where only the parent's kill applies)
    except ImportError:
        return
    # Address space well above DuckDB's own memory limit: DuckDB reserves virtual memory it never touches.
    address_space = (memory_mb * 4 + 512) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    # No file may be written, not even a temporary one.
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _connect(memory_mb: int) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "allow_community_extensions": False,
            "allow_unsigned_extensions": False,
            "threads": 1,
            "memory_limit": f"{memory_mb}MB",
            "max_temp_directory_size": "0KB",
            "temp_directory": "",
        },
    )
    # Last: from here on no SET can change anything above, whoever writes it (dataset or candidate).
    connection.execute("SET lock_configuration = true")
    return connection


def _cell(value: object) -> Cell:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.date | datetime.time | datetime.datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return str(value)[:MAX_CELL_CHARS]


def _message(error: BaseException) -> str:
    return str(error)[:MAX_MESSAGE_CHARS]


def _run(tables: list[dict[str, object]], query: str, *, memory_mb: int, max_rows: int) -> dict[str, object]:
    try:
        connection = _connect(memory_mb)
    except duckdb.Error:
        return {"ok": False, "kind": "resource_limit", "message": None}
    try:
        try:
            _load(connection, tables)
        except InvalidDatasetError, KeyError, TypeError, ValueError:
            return {"ok": False, "kind": "invalid_dataset", "message": None}
        cursor = connection.execute(query)
        if not cursor.description:
            return {"ok": True, "columns": [], "rows": [], "truncated": False}
        columns = [str(column[0]) for column in cursor.description]
        fetched = cursor.fetchmany(max_rows + 1)
        rows = [[_cell(value) for value in row] for row in fetched[:max_rows]]
        return {"ok": True, "columns": columns, "rows": rows, "truncated": len(fetched) > max_rows}
    except duckdb.OutOfMemoryException:
        return {"ok": False, "kind": "resource_limit", "message": None}
    except duckdb.PermissionException:
        return {"ok": False, "kind": "forbidden", "message": None}
    except duckdb.Error as error:
        if _LOCKED in str(error):
            return {"ok": False, "kind": "forbidden", "message": None}
        return {"ok": False, "kind": "sql_error", "message": _message(error)}
    except MemoryError:
        return {"ok": False, "kind": "resource_limit", "message": None}
    finally:
        connection.close()


def main() -> None:
    request = json.loads(sys.stdin.read())
    memory_mb = int(request["memory_mb"])
    max_rows = int(request["max_rows"])
    _limit_resources(memory_mb, int(request["cpu_seconds"]))
    queries: dict[str, str] = request["queries"]
    cases = [
        {name: _run(tables, sql, memory_mb=memory_mb, max_rows=max_rows) for name, sql in queries.items()}
        for tables in request["datasets"]
    ]
    sys.stdout.write(json.dumps({"cases": cases}))


if __name__ == "__main__":
    main()
