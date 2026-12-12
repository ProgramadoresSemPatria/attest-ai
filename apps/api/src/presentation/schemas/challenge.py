"""The challenge as the candidate sees it while solving it: the scenario and, per part, only what is visible.

Never in here (BR-002): a part's expected solution, its hidden datasets or tests, or its prepared questions.
Every field is built explicitly from the stored challenge, never by copying the whole record.
"""

from typing import Annotated, Literal

from pydantic import Field

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    SourceFile,
    SqlPartContent,
    TableData,
    TypeScriptPartContent,
)
from src.presentation.schemas.auth import ApiModel


class ColumnOut(ApiModel):
    name: str
    sql_type: str


class TableOut(ApiModel):
    """A visible table; each cell is text in its column type's literal form, or None for SQL NULL."""

    name: str
    columns: tuple[ColumnOut, ...]
    rows: tuple[tuple[str | None, ...], ...]


class SqlPartOut(ApiModel):
    """A Data Engineer part: the statement, the starting query and the visible tables only."""

    kind: Literal["sql"] = "sql"
    statement: str
    starter_code: str
    tables: tuple[TableOut, ...]


class SourceFileOut(ApiModel):
    path: str
    content: str


class TypeScriptPartOut(ApiModel):
    """A Full Stack part: the statement, the starting module, the read-only files and the visible tests."""

    kind: Literal["typescript"] = "typescript"
    statement: str
    starter_code: str
    files: tuple[SourceFileOut, ...]
    visible_tests: tuple[SourceFileOut, ...]


type PartOut = Annotated[SqlPartOut | TypeScriptPartOut, Field(discriminator="kind")]


class ChallengeOut(ApiModel):
    seed: int
    scenario: str
    parts: tuple[PartOut, ...]


def _table(table: TableData) -> TableOut:
    return TableOut(
        name=table.name,
        columns=tuple(ColumnOut(name=column.name, sql_type=column.sql_type) for column in table.columns),
        rows=table.rows,
    )


def _source(source: SourceFile) -> SourceFileOut:
    return SourceFileOut(path=source.path, content=source.content)


def part_out(part: ChallengePart) -> SqlPartOut | TypeScriptPartOut:
    """Copy only the visible fields of a part, chosen by the kind of its content."""
    match part.content:
        case SqlPartContent(visible_tables=tables):
            return SqlPartOut(
                statement=part.statement,
                starter_code=part.starter_code,
                tables=tuple(_table(table) for table in tables),
            )
        case TypeScriptPartContent(files=files, visible_tests=visible_tests):
            return TypeScriptPartOut(
                statement=part.statement,
                starter_code=part.starter_code,
                files=tuple(_source(source) for source in files),
                visible_tests=tuple(_source(source) for source in visible_tests),
            )


def challenge_out(challenge: GeneratedChallenge) -> ChallengeOut:
    return ChallengeOut(
        seed=challenge.seed,
        scenario=challenge.scenario,
        parts=tuple(part_out(part) for part in challenge.parts),
    )
