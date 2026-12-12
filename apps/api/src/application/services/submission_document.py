"""The whole submission as one text, and the challenge as the AI reads it (BR-006, BR-007).

The interview and grading read one document: each part's code after a header line naming the part, in the
challenge's order. A question's citation is checked against that document, and stored as it; `locate` turns
it back into a part and lines inside that part's own code, which is what the candidate's editor shows.
"""

from dataclasses import dataclass

from src.application.dto.challenge import GeneratedChallenge, SqlPartContent, TableData
from src.domain.value_objects.code_citation import CodeCitation


def _header(position: int) -> str:
    return f"-- Part {position}"


def submitted_document(codes: tuple[str, ...]) -> str:
    """Each part's code under its header; a part's code keeps its own lines exactly."""
    return "\n".join(f"{_header(position)}\n{code}" for position, code in enumerate(codes, start=1))


@dataclass(frozen=True, slots=True, kw_only=True)
class PartCitation:
    """A citation inside one part's own code: the part from 1, its lines from 1, inclusive."""

    part: int
    line_start: int
    line_end: int


def locate(citation: CodeCitation, codes: tuple[str, ...]) -> PartCitation | None:
    """The part and its lines a document citation points at; None when it covers a header or two parts."""
    first = 1
    for position, code in enumerate(codes, start=1):
        lines = len(code.split("\n"))
        start, end = first + 1, first + lines  # the header is on line `first`
        if start <= citation.line_start and citation.line_end <= end:
            return PartCitation(
                part=position,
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
    """What the candidate saw: the scenario, then each part's statement and visible tables. No answer key."""
    sections = [challenge.scenario]
    for position, part in enumerate(challenge.parts, start=1):
        sections.append(f"Part {position}: {part.statement}")
        if isinstance(part.content, SqlPartContent):
            sections.extend(_table_text(table) for table in part.content.visible_tables)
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
