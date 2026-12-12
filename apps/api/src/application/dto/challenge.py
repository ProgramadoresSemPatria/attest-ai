"""What the challenge ports answer, free of any provider's schema (ADR 0003).

A generated challenge holds its answer key: every expected solution, hidden dataset, hidden test and prepared
question stays on the server and never reaches a response, a log or the HTML (BR-002).
"""

from dataclasses import dataclass, field
from enum import StrEnum

from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True)
class TableColumn:
    """`sql_type` is one of the domain's `SQL_COLUMN_TYPES`."""

    name: str
    sql_type: str


@dataclass(frozen=True, slots=True)
class TableData:
    """A table's columns and rows; each cell is text (None is SQL NULL), cast to its column's type on load."""

    name: str
    columns: tuple[TableColumn, ...]
    rows: tuple[tuple[str | None, ...], ...]


@dataclass(frozen=True, slots=True)
class HiddenDataset:
    """Edge-case data only, never expected rows: the answer key comes from running the expected solution.

    Secret (BR-002).
    """

    edge_case: str
    tables: tuple[TableData, ...]


@dataclass(frozen=True, slots=True)
class SqlPartContent:
    """The candidate sees `visible_tables`; `hidden_datasets` never leave the server (BR-002)."""

    visible_tables: tuple[TableData, ...]
    hidden_datasets: tuple[HiddenDataset, ...]


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    content: str


@dataclass(frozen=True, slots=True)
class TypeScriptPartContent:
    """`files` are read-only files beside the module the candidate edits (maybe none); tests are Vitest.

    The candidate sees `files` and `visible_tests`; `hidden_tests` never leave the server (BR-002).
    """

    files: tuple[SourceFile, ...]
    visible_tests: tuple[SourceFile, ...]
    hidden_tests: tuple[SourceFile, ...]


@dataclass(frozen=True, slots=True)
class ChallengePart:
    """One part of the scenario, with its checks and the questions the interview asks about it.

    `starter_code` (an SQL query or a TS module) is what the candidate starts editing and fails the hidden
    checks; `expected_solution` passes them. `expected_solution` and `prepared_questions` (asked in the
    interview after the test) never leave the server (BR-002).
    """

    statement: str
    starter_code: str
    expected_solution: str
    prepared_questions: tuple[str, ...]
    content: SqlPartContent | TypeScriptPartContent


@dataclass(frozen=True, slots=True)
class GeneratedChallenge:
    """The whole challenge of one assessment; `seed` is picked by the server, not the AI."""

    track: Track
    seed: int
    scenario: str
    parts: tuple[ChallengePart, ...]


type Cell = str | int | float | bool | None

# One dataset an execution loads: the tables, each created with its columns and filled with its rows.
type Dataset = tuple[TableData, ...]


class ExecutionFailure(StrEnum):
    """Why a query gave no rows. Only a SQL error carries DuckDB's message, for the candidate to fix it."""

    SQL_ERROR = "sql_error"
    FORBIDDEN = "forbidden"  # a file, the network, an extension or the locked configuration (BR-003)
    RESOURCE_LIMIT = "resource_limit"
    TIME_LIMIT = "time_limit"
    # The dataset itself did not load (a cell that does not cast to its column type): no query ran on it.
    INVALID_DATASET = "invalid_dataset"


@dataclass(frozen=True, slots=True, kw_only=True)
class QueryRows:
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    # More rows than the executor returns: the result is incomplete, so it never matches.
    truncated: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class QueryFailed:
    kind: ExecutionFailure
    message: str | None = None


type QueryOutcome = QueryRows | QueryFailed


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseRun:
    """One dataset: the expected solution's outcome and the candidate's, each on a fresh copy of it."""

    expected: QueryOutcome = field(repr=False)
    candidate: QueryOutcome


@dataclass(frozen=True, slots=True, kw_only=True)
class SqlRun:
    """One execution: a case per dataset, the visible one first; empty when the whole run was stopped."""

    cases: tuple[CaseRun, ...]
    # Set when the child was killed or failed as a whole: then no case counts as passed (ADR 0002).
    stopped: ExecutionFailure | None = None
