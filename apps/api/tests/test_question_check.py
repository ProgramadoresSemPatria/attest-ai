"""BR-006 (and BR-005): the deterministic check every AI question passes before it is shown."""

import pytest

from src.domain.entities.interview import CodeCitation
from src.domain.policies.question_check import (
    MAX_QUESTION_CHARS,
    QuestionDefect,
    check_question,
    cites_any,
    paste_lines,
)

PART_CODE = {
    1: "SELECT customer_id,\n       SUM(amount) AS total\nFROM orders\nGROUP BY customer_id;",
    2: (
        "SELECT *,\n"
        "       ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY created_at) AS rn\n"
        "FROM orders\n"
        "WHERE status = 'paid';"
    ),
}
QUESTION = "Why ROW_NUMBER() and not RANK() on this line?"


def _check(
    *, part: int = 2, text: str = QUESTION, start: int = 2, end: int = 2, snippet: str = "ROW_NUMBER() OVER"
) -> QuestionDefect | None:
    citation = CodeCitation(line_start=start, line_end=end, snippet=snippet)
    return check_question(part=part, text=text, citation=citation, part_code=PART_CODE)


def test_br006_accepts_a_snippet_that_is_on_the_cited_lines() -> None:
    assert _check() is None


@pytest.mark.parametrize(
    "snippet",
    [
        "ROW_NUMBER()   OVER",  # extra spaces
        "ROW_NUMBER()\nOVER",  # a line break the model added
        "WHERE status = \u2018paid\u2019",  # curly quotes the model wrote
    ],
)
def test_br006_normalizes_quotes_and_spaces_on_both_sides(snippet: str) -> None:
    start, end = (4, 4) if "WHERE" in snippet else (2, 2)
    assert _check(start=start, end=end, snippet=snippet) is None


def test_br006_accepts_a_snippet_spanning_the_cited_lines() -> None:
    assert _check(start=3, end=4, snippet="FROM orders WHERE status") is None


def test_br006_refuses_an_abbreviated_snippet() -> None:
    assert _check(snippet="ROW_NUMBER() ... created_at") is QuestionDefect.SNIPPET_MISMATCH


def test_br006_refuses_a_snippet_that_exists_only_outside_the_cited_lines() -> None:
    assert _check(start=3, end=3, snippet="ROW_NUMBER() OVER") is QuestionDefect.SNIPPET_MISMATCH


def test_br006_refuses_an_invented_snippet() -> None:
    assert _check(snippet="DENSE_RANK() OVER") is QuestionDefect.SNIPPET_MISMATCH


@pytest.mark.parametrize(("start", "end"), [(0, 1), (2, 5), (3, 2), (-1, 2)])
def test_br006_refuses_lines_outside_the_part(start: int, end: int) -> None:
    assert _check(start=start, end=end) is QuestionDefect.LINES_OUT_OF_RANGE


def test_br006_refuses_an_unknown_part() -> None:
    assert _check(part=3) is QuestionDefect.UNKNOWN_PART


def test_br006_refuses_a_snippet_too_short_to_anchor_the_question() -> None:
    assert _check(snippet=" ( ") is QuestionDefect.SNIPPET_TOO_SHORT


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_br006_refuses_a_code_block_in_the_question(fence: str) -> None:
    text = f"Compare with this:\n{fence}sql\nSELECT 1;\n{fence}"
    assert _check(text=text) is QuestionDefect.CODE_BLOCK


def test_br006_caps_the_question_length() -> None:
    assert _check(text="a" * MAX_QUESTION_CHARS) is None
    assert _check(text="a" * (MAX_QUESTION_CHARS + 1)) is QuestionDefect.TOO_LONG


def test_br006_refuses_an_empty_question() -> None:
    assert _check(text="   \n ") is QuestionDefect.EMPTY


def test_br005_finds_a_pasted_snippet_in_the_final_code_whatever_its_spacing() -> None:
    pasted = "ROW_NUMBER() OVER (PARTITION BY customer_id\n ORDER BY created_at)"
    assert paste_lines(PART_CODE[2], pasted) == (2, 2)
    assert paste_lines(PART_CODE[1], "SUM(amount) AS total FROM orders") == (2, 3)


def test_br005_a_pasted_snippet_no_longer_in_the_code_has_no_lines() -> None:
    assert paste_lines(PART_CODE[1], "DENSE_RANK()") is None
    assert paste_lines(PART_CODE[1], "  \n ") is None


def test_br005_a_citation_covers_a_paste_when_their_lines_overlap() -> None:
    citation = CodeCitation(line_start=2, line_end=3, snippet="SUM(amount)")
    assert cites_any(citation, [(3, 4)])
    assert not cites_any(citation, [(4, 4), (1, 1)])
