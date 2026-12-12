"""What the challenge ports answer, free of any provider's schema (ADR 0003)."""

from dataclasses import dataclass, field
from enum import StrEnum

type Cell = str | int | float | bool | None


@dataclass(frozen=True, slots=True, kw_only=True)
class GeneratedChallenge:
    """A new challenge (BR-002): what the candidate sees, and the answer key, which never leaves the server.

    `dataset_sql` creates the visible tables and rows. Each hidden case is more setup SQL that builds the same
    tables with other rows (edge cases); a hidden test passes when the candidate's query returns, on that
    case, what the expected solution returns. The answer key stays out of the repr.
    """

    seed: int
    statement: str
    dataset_sql: str
    expected_solution: str = field(repr=False)
    hidden_cases: tuple[str, ...] = field(repr=False)


class ExecutionFailure(StrEnum):
    """Why a query gave no rows. Only a SQL error carries DuckDB's message, for the candidate to fix it."""

    SQL_ERROR = "sql_error"
    FORBIDDEN = "forbidden"  # a file, the network, an extension or the locked configuration (BR-003)
    RESOURCE_LIMIT = "resource_limit"
    TIME_LIMIT = "time_limit"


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
