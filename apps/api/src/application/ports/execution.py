from dataclasses import dataclass
from typing import Protocol

type Row = tuple[object, ...]


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    rows: tuple[Row, ...]
    truncated: bool


class ExecutionFailed(Exception):
    """The query did not run. The message is safe to show the candidate."""


class SqlExecutor(Protocol):
    async def run(self, setup_sql: str, query: str) -> ExecutionResult: ...
