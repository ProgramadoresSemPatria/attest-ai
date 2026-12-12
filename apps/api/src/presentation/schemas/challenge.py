"""The parts of a challenge as the candidate sees them while solving it.

Never in here (BR-002): a part's expected solution, its hidden datasets or tests, or its prepared questions.
Every field is built explicitly from the generated challenge, never by copying the whole record.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from src.application.dto.challenge import (
    ChallengePart,
    PythonPartContent,
    SourceFile,
    SqlPartContent,
    TableData,
    TypeScriptPartContent,
)
from src.application.services.part_tests import VisiblePartRun


class ColumnResponse(BaseModel):
    name: str
    sql_type: str


class TableResponse(BaseModel):
    name: str
    columns: list[ColumnResponse]
    rows: list[list[str | None]]


class SqlPartResponse(BaseModel):
    """A Data Engineer part: the statement, the starting query and the visible tables only."""

    kind: Literal["sql"] = "sql"
    statement: str
    starter_code: str
    tables: list[TableResponse]


class SourceFileResponse(BaseModel):
    path: str
    content: str


class TypeScriptPartResponse(BaseModel):
    """A Full Stack part: the statement, the starting module, the read-only files and the visible tests."""

    kind: Literal["typescript"] = "typescript"
    statement: str
    starter_code: str
    files: list[SourceFileResponse]
    visible_tests: list[SourceFileResponse]


class PythonPartResponse(BaseModel):
    """An AI Engineer part, with the same fields as a Full Stack one."""

    kind: Literal["python"] = "python"
    statement: str
    starter_code: str
    files: list[SourceFileResponse]
    visible_tests: list[SourceFileResponse]


type AnyPartResponse = SqlPartResponse | TypeScriptPartResponse | PythonPartResponse
type PartResponse = Annotated[AnyPartResponse, Field(discriminator="kind")]


def _table(table: TableData) -> TableResponse:
    return TableResponse(
        name=table.name,
        columns=[ColumnResponse(name=column.name, sql_type=column.sql_type) for column in table.columns],
        rows=[list(row) for row in table.rows],
    )


def _source(source: SourceFile) -> SourceFileResponse:
    return SourceFileResponse(path=source.path, content=source.content)


def part_response(part: ChallengePart) -> AnyPartResponse:
    """Copy only the visible fields of a part, chosen by the kind of its content."""
    match part.content:
        case SqlPartContent(visible_tables=tables):
            return SqlPartResponse(
                statement=part.statement,
                starter_code=part.starter_code,
                tables=[_table(table) for table in tables],
            )
        case TypeScriptPartContent(files=files, visible_tests=visible_tests):
            return TypeScriptPartResponse(
                statement=part.statement,
                starter_code=part.starter_code,
                files=[_source(source) for source in files],
                visible_tests=[_source(source) for source in visible_tests],
            )
        case PythonPartContent(files=files, visible_tests=visible_tests):
            return PythonPartResponse(
                statement=part.statement,
                starter_code=part.starter_code,
                files=[_source(source) for source in files],
                visible_tests=[_source(source) for source in visible_tests],
            )


type CellValue = str | int | float | bool | None


class ChallengeExecuteResponse(BaseModel):
    visible_pass: bool
    error: str | None = None
    rows: list[list[CellValue]] | None = None
    truncated: bool = False


def challenge_execute_response(run: VisiblePartRun) -> ChallengeExecuteResponse:
    rows: list[list[CellValue]] | None = None
    if run.rows is not None:
        rows = [[_cell(value) for value in row] for row in run.rows]
    return ChallengeExecuteResponse(
        visible_pass=run.visible_pass, error=run.error, rows=rows, truncated=run.truncated
    )


def _cell(value: object) -> CellValue:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)
