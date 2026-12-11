"""What `POST /challenge/generate` answers: only what the candidate sees while solving the challenge.

Never in here (BR-002): a part's expected solution, its hidden datasets or tests, or its prepared questions.
Every field is built explicitly from the generated challenge, never by copying the whole record.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    SourceFile,
    SqlPartContent,
    TableData,
    TypeScriptPartContent,
)
from src.domain.value_objects.track import Track


class ChallengeBase(BaseModel):
    track: Track = Field(..., description="Challenge track (BR-001)")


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


type PartResponse = Annotated[SqlPartResponse | TypeScriptPartResponse, Field(discriminator="kind")]


class ChallengeResponse(ChallengeBase):
    """The challenge as the candidate sees it; the answer key stays on the server (BR-002)."""

    id: str
    seed: int
    scenario: str
    parts: list[PartResponse]
    created_at: datetime | None


def _table(table: TableData) -> TableResponse:
    return TableResponse(
        name=table.name,
        columns=[ColumnResponse(name=column.name, sql_type=column.sql_type) for column in table.columns],
        rows=[list(row) for row in table.rows],
    )


def _source(source: SourceFile) -> SourceFileResponse:
    return SourceFileResponse(path=source.path, content=source.content)


def part_response(part: ChallengePart) -> SqlPartResponse | TypeScriptPartResponse:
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


def challenge_response(
    generated: GeneratedChallenge, *, challenge_id: str, created_at: datetime | None
) -> ChallengeResponse:
    return ChallengeResponse(
        id=challenge_id,
        track=generated.track,
        seed=generated.seed,
        scenario=generated.scenario,
        parts=[part_response(part) for part in generated.parts],
        created_at=created_at,
    )
