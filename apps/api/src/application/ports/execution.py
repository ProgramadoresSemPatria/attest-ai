"""Ports for running candidate or expected code in isolation (BR-003): SQL (ADR 0002), and the test files of a
Python or TypeScript part (ADR 0011)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from src.application.dto.challenge import PythonPartContent, TableData, TypeScriptPartContent

type Row = tuple[object, ...]


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """`truncated` means the query gave more rows than the cap, so `rows` is not its whole answer."""

    rows: tuple[Row, ...]
    truncated: bool


class ExecutionFailure(StrEnum):
    QUERY = "query"
    DATASET = "dataset"  # the tables or the test files did not load: the challenge is broken, not the code
    TIME_LIMIT = "time_limit"
    RESOURCE_LIMIT = "resource_limit"


class ExecutionFailed(Exception):
    """The query gave no result. The message has no server detail, but it may quote the data it ran on: never
    show the one of a hidden dataset (BR-002)."""

    def __init__(self, reason: ExecutionFailure, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class ExecutionBusy(Exception):
    """Every execution slot stayed taken, or the sandbox did not answer: nothing was decided about the code,
    and the same request can be sent again."""


class SqlExecutor(Protocol):
    async def run(self, tables: Sequence[TableData], query: str) -> ExecutionResult:
        """Run `query` on a database that holds only `tables` and is discarded afterwards.

        Raises `ExecutionFailed` or `ExecutionBusy`.
        """
        ...


@dataclass(frozen=True, slots=True)
class CodeResult:
    """One answer per test file, in the content's order. `visible_output` is what the failed visible tests
    printed, safe to show; what a hidden test printed never comes here (BR-002)."""

    visible: tuple[bool, ...]
    hidden: tuple[bool, ...]
    visible_output: str


class CodeExecutor(Protocol):
    async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
        """Run each test file of `content` on `code`, in a sandbox that is discarded afterwards.

        A file passes when at least one of its tests ran and every one passed. Code that breaks or passes a
        limit only fails its tests. Raises `ExecutionBusy`, or `ExecutionFailed` (`DATASET`) when the test
        files cannot be loaded.
        """
        ...
