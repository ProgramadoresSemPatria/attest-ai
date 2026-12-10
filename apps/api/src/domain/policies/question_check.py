"""The deterministic check of an AI interview question (BR-006) and where a pasted snippet sits (BR-005).

Normalizing is not loosening: quotes and whitespace are made canonical on both sides, so a model that retypes
`'paid'` with curly quotes or breaks a line still matches, while an abbreviated, invented or misplaced
snippet does not. No AI is involved, so a prompt-injected output cannot talk its way through.
"""

import unicodedata
from collections.abc import Iterable, Mapping
from enum import StrEnum

from src.domain.entities.interview import CodeCitation

MAX_QUESTION_CHARS = 500
MIN_SNIPPET_CHARS = 3

# Curly and low quotes a model may type for the straight ones: U+2018 to U+201B and U+201C to U+201F.
_QUOTES = str.maketrans(
    dict.fromkeys("\u2018\u2019\u201a\u201b", "'") | dict.fromkeys("\u201c\u201d\u201e\u201f", '"')
)
_CODE_FENCES = ("```", "~~~")


class QuestionDefect(StrEnum):
    EMPTY = "empty"
    TOO_LONG = "too_long"
    CODE_BLOCK = "code_block"
    UNKNOWN_PART = "unknown_part"
    LINES_OUT_OF_RANGE = "lines_out_of_range"
    SNIPPET_TOO_SHORT = "snippet_too_short"
    SNIPPET_MISMATCH = "snippet_mismatch"


def _normalized_with_lines(text: str) -> tuple[str, list[int]]:
    """Canonical text (NFKC, straight quotes, each whitespace run one space, trimmed) and, for each of its
    characters, the 1-based line of the source it came from."""
    chars: list[str] = []
    lines: list[int] = []
    pending_space = False
    for number, line in enumerate(text.splitlines(), start=1):
        for char in unicodedata.normalize("NFKC", line).translate(_QUOTES) + "\n":
            if char.isspace():
                pending_space = bool(chars)
                continue
            if pending_space:
                chars.append(" ")
                lines.append(number)
                pending_space = False
            chars.append(char)
            lines.append(number)
    return "".join(chars), lines


def normalize(text: str) -> str:
    return _normalized_with_lines(text)[0]


def check_question(
    *, part: int, text: str, citation: CodeCitation, part_code: Mapping[int, str]
) -> QuestionDefect | None:
    """The first defect of an AI question against the submitted code of each part, or None when it may be
    shown. The caller asks again with the defect as the reason; a defective question is never shown."""
    if not text.strip():
        return QuestionDefect.EMPTY
    if len(text) > MAX_QUESTION_CHARS:
        return QuestionDefect.TOO_LONG
    if any(fence in text for fence in _CODE_FENCES):
        return QuestionDefect.CODE_BLOCK
    code = part_code.get(part)
    if code is None:
        return QuestionDefect.UNKNOWN_PART
    code_lines = code.splitlines()
    if not 1 <= citation.line_start <= citation.line_end <= len(code_lines):
        return QuestionDefect.LINES_OUT_OF_RANGE
    snippet = normalize(citation.snippet)
    if len(snippet) < MIN_SNIPPET_CHARS:
        return QuestionDefect.SNIPPET_TOO_SHORT
    cited = normalize("\n".join(code_lines[citation.line_start - 1 : citation.line_end]))
    if snippet not in cited:
        return QuestionDefect.SNIPPET_MISMATCH
    return None


def paste_lines(code: str, pasted: str) -> tuple[int, int] | None:
    """The first and last line of the submitted code that hold a pasted snippet, or None when the snippet is
    blank or no longer in the code (BR-005)."""
    needle = normalize(pasted)
    if not needle:
        return None
    haystack, lines = _normalized_with_lines(code)
    start = haystack.find(needle)
    if start < 0:
        return None
    return lines[start], lines[start + len(needle) - 1]


def cites_any(citation: CodeCitation, ranges: Iterable[tuple[int, int]]) -> bool:
    """Whether the cited lines overlap any of the given line ranges, such as where pasted snippets sit."""
    return any(citation.line_start <= last and first <= citation.line_end for first, last in ranges)
