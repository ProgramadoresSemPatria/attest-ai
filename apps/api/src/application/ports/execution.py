"""Port for running one query of candidate or expected SQL in isolation (BR-003, ADR 0002)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from src.application.dto.challenge import TableData

type Row = tuple[object, ...]


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """`truncated` means the query gave more rows than the cap, so `rows` is not its whole answer."""

    rows: tuple[Row, ...]
    truncated: bool


class ExecutionFailure(StrEnum):
    QUERY = "query"
    DATASET = "dataset"  # the tables did not load: the challenge is broken, not the query
    TIME_LIMIT = "time_limit"
    RESOURCE_LIMIT = "resource_limit"


class ExecutionFailed(Exception):
    """The query gave no result. The message has no server detail, but it may quote the data it ran on: never
    show the one of a hidden dataset (BR-002)."""

    def __init__(self, reason: ExecutionFailure, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class ExecutionBusy(Exception):
    """Every execution slot stayed taken: nothing ran, and the same request can be sent again."""


class SqlExecutor(Protocol):
    async def run(self, tables: Sequence[TableData], query: str) -> ExecutionResult:
        """Run `query` on a database that holds only `tables` and is discarded afterwards.

        Raises `ExecutionFailed` or `ExecutionBusy`.
        """
        ...
