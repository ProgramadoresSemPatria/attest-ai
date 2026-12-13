"""The answered code as one text, and the challenge as the AI reads it (BR-006, BR-007).

The interview and grading read one document: each answered part's code after a header line naming the part,
in the challenge's order. Unanswered parts are left out: no question is about them (BR-006). A question's
citation is checked against that document, and stored as it; `locate` turns it back into a part and lines
inside that part's own code, which is what the candidate's editor shows.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from src.application.dto.challenge import (
    GeneratedChallenge,
    PythonPartContent,
    SqlPartContent,
    TableData,
    TypeScriptPartContent,
)
from src.domain.value_objects.code_citation import CodeCitation


@dataclass(frozen=True, slots=True, kw_only=True)
class AnsweredCode:
    part: int  # 1-based
    code: str


def answered_codes(codes: Sequence[str], answered: Sequence[int]) -> tuple[AnsweredCode, ...]:
    return tuple(AnsweredCode(part=number, code=codes[number - 1]) for number in answered)


def _header(part: int) -> str:
    # A line in no language's syntax, so it reads as a label, not as code.
    return f"=== Part {part} ==="


def submitted_document(parts: Sequence[AnsweredCode]) -> str:
    """Each answered part's code under its header; a part's code keeps its own lines exactly."""
    return "\n".join(f"{_header(part.part)}\n{part.code}" for part in parts)


@dataclass(frozen=True, slots=True, kw_only=True)
class PartCitation:
    """A citation inside one part's own code: the part from 1, its lines from 1, inclusive."""

    part: int
    line_start: int
    line_end: int


def locate(citation: CodeCitation, parts: Sequence[AnsweredCode]) -> PartCitation | None:
    """The part and its lines a document citation points at; None when it covers a header or two parts."""
    first = 1
    for part in parts:
        lines = len(part.code.split("\n"))
        start, end = first + 1, first + lines  # the header is on line `first`
        if start <= citation.line_start and citation.line_end <= end:
            return PartCitation(
                part=part.part,
                line_start=citation.line_start - first,
                line_end=citation.line_end - first,
            )
        first = end + 1
    return None


def _table_text(table: TableData) -> str:
    columns = ", ".join(f"{column.name} {column.sql_type}" for column in table.columns)
    rows = "\n".join(" | ".join("NULL" if cell is None else cell for cell in row) for row in table.rows)
    return f"Table {table.name} ({columns})\n{rows}".rstrip()


def challenge_text(challenge: GeneratedChallenge) -> str:
    """What the candidate saw: the scenario, then each part's statement and its visible tables or files.

    No answer key: no expected solution, hidden dataset, hidden test or prepared question.
    """
    sections = [challenge.scenario]
    for position, part in enumerate(challenge.parts, start=1):
        sections.append(f"Part {position}: {part.statement}")
        content = part.content
        if isinstance(content, SqlPartContent):
            sections.extend(_table_text(table) for table in content.visible_tables)
        elif isinstance(content, PythonPartContent | TypeScriptPartContent):
            sections.extend(
                f"File {source.path}\n{source.content}" for source in (*content.files, *content.visible_tests)
            )
    return "\n\n".join(sections)


def answer_key_texts(challenge: GeneratedChallenge) -> tuple[str, tuple[str, ...]]:
    """Each part's expected solution together, and each hidden dataset as text (BR-002): the leak check."""
    expected = "\n\n".join(part.expected_solution for part in challenge.parts)
    hidden: list[str] = []
    for part in challenge.parts:
        if isinstance(part.content, SqlPartContent):
            for dataset in part.content.hidden_datasets:
                tables = "\n".join(_table_text(table) for table in dataset.tables)
                hidden.append(f"{dataset.edge_case}\n{tables}")
        else:
            hidden.extend(source.content for source in part.content.hidden_tests)
    return expected, tuple(hidden)
