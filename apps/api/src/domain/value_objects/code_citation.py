from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeCitation:
    """The lines of the submitted code a question is about, 1-based and inclusive, and a snippet that must
    appear on them (BR-006). The server checks both before the question is shown."""

    line_start: int
    line_end: int
    snippet: str = field(repr=False)
