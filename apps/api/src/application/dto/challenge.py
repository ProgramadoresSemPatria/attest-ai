"""What the challenge ports answer, free of any provider's schema (ADR 0003).

A generated challenge holds its answer key: every expected solution, hidden dataset, hidden test and prepared
question stays on the server and never reaches a response, a log or the HTML (BR-002).
"""

from dataclasses import dataclass
from typing import Literal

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
    """The candidate sees `visible_tables`; `hidden_datasets` never leave the server (BR-002).

    `row_order_matters`: the statement asks for an order, so the same rows in another one fail (BR-004).
    """

    visible_tables: tuple[TableData, ...]
    hidden_datasets: tuple[HiddenDataset, ...]
    row_order_matters: bool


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
class PythonPartContent:
    """As `TypeScriptPartContent`, in Python with pytest files. `kind` tells the two apart when stored."""

    files: tuple[SourceFile, ...]
    visible_tests: tuple[SourceFile, ...]
    hidden_tests: tuple[SourceFile, ...]
    kind: Literal["python"] = "python"


@dataclass(frozen=True, slots=True)
class ChallengePart:
    """One part of the scenario, with its checks and the questions the interview asks about it.

    `starter_code` (an SQL query, a TS or a Python module) is what the candidate starts editing and fails the
    hidden checks; `expected_solution` passes them. `prepared_questions` are asked in the interview after the
    test; `answer_points` has, for each of them, the points a good answer covers: written by the team, empty
    when the AI wrote the part (BR-018). None of these three leaves the server (BR-002).
    """

    statement: str
    starter_code: str
    expected_solution: str
    prepared_questions: tuple[str, ...]
    content: SqlPartContent | TypeScriptPartContent | PythonPartContent
    answer_points: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class GeneratedChallenge:
    """The whole challenge of one assessment; `seed` is picked by the server, not the AI.

    `blueprint_ids` names the Blueprint of each part, kept for audit; empty when the AI wrote the challenge.
    """

    track: Track
    seed: int
    scenario: str
    parts: tuple[ChallengePart, ...]
    blueprint_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SubmissionEvaluation:
    technical_score: float
    reasoning_score: float
    initial_question: str
