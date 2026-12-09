"""Runs one query in a fresh in-memory DuckDB (ADR 0002). Started by DuckDbExecutor as `python -I`, in a child
process with no environment: it imports nothing from the API, reads the job from stdin and writes JSON."""

import json
import sys
from decimal import Decimal

import duckdb

_NO_ACCESS = "File and network access is not allowed."


def _limit_cpu(seconds: int) -> None:
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))


def _cell(value: object) -> object:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


def _run(job: dict[str, object]) -> dict[str, object]:
    max_rows = int(str(job["max_rows"]))
    connection = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
            "memory_limit": f"{job['memory_mb']}MB",
            "threads": 1,
            "lock_configuration": True,
        },
    )
    try:
        if job["setup"]:
            connection.execute(str(job["setup"]))
        rows = connection.execute(str(job["query"])).fetchmany(max_rows + 1)
    except duckdb.PermissionException, duckdb.IOException:
        return {"error": _NO_ACCESS}
    except duckdb.Error as error:
        return {"error": str(error).splitlines()[0][:300]}
    cells = [[_cell(value) for value in row] for row in rows[:max_rows]]
    return {"rows": cells, "truncated": len(rows) > max_rows}


def main() -> None:
    job = json.load(sys.stdin)
    _limit_cpu(int(job["cpu_seconds"]))
    json.dump(_run(job), sys.stdout)


if __name__ == "__main__":
    main()
