"""The next Socratic question of an interview (BR-005, BR-006), proposed by the AI and checked by the server.

One call proposes one question from the interview so far. `accept_question` checks what a schema cannot: the
question cites lines of the submitted code and a snippet on them (the question check), covers a pasted
snippet by the 2nd question when one is still in the code, and reveals no part of the answer key. It drives
no turn, stores nothing and keeps no state: orchestration is D-09, outside this module. Nothing here retries,
falls back or calls a provider: that is the AI platform's.
"""

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, StringConstraints

from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, ModelPrompt
from src.application.services.evaluation_content import (
    CANDIDATE_CONTENT_RULE,
    INTERVIEW_MAX_TURNS,
    INTERVIEW_MIN_TURNS,
    Quote,
    StrictSchema,
    answer_key_runs,
    base_server_facts,
    candidate_document,
    normalize,
    require_no_leak,
)
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.policies.question_check import (
    MAX_QUESTION_CHARS,
    QuestionDefect,
    check_question,
    cites_any,
    paste_lines,
)
from src.domain.value_objects.code_citation import CodeCitation

QuestionText = Annotated[str, StringConstraints(min_length=10, max_length=MAX_QUESTION_CHARS, pattern=r"\S")]
LineNumber = Annotated[int, Field(ge=1)]

_DEFECT_RULES = {
    QuestionDefect.EMPTY: EvaluationRule.MISSING_QUESTION,
    QuestionDefect.TOO_LONG: EvaluationRule.RANGE,
    QuestionDefect.CODE_BLOCK: EvaluationRule.CODE_BLOCK,
    QuestionDefect.LINES_OUT_OF_RANGE: EvaluationRule.UNGROUNDED_EVIDENCE,
    QuestionDefect.SNIPPET_TOO_SHORT: EvaluationRule.UNGROUNDED_EVIDENCE,
    QuestionDefect.SNIPPET_MISMATCH: EvaluationRule.UNGROUNDED_EVIDENCE,
}


class QuestionDraft(StrictSchema):
    text: QuestionText
    line_start: LineNumber
    line_end: LineNumber
    snippet: Quote


class QuestionProposal(StrictSchema):
    """`question` is null only when the AI has nothing more to ask, allowed after the 2nd answer (BR-006)."""

    question: QuestionDraft | None


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewQuestion:
    text: str
    citation: CodeCitation
    covers_pasted_snippet: bool


INTERVIEW_SYSTEM_PROMPT = f"""You are the interviewer in a Socratic technical interview of attest.ai. The \
candidate has submitted a solution to the challenge in `server_facts`, on the track named there.

{CANDIDATE_CONTENT_RULE}

Ask one question about a concrete decision in the submitted code, such as why one construct and not another \
on a given line, or what happens on an edge case. Never a generic question about the track. If the last \
answer was vague, you may go deeper into it with a new question; never repeat an earlier one. At most \
{MAX_QUESTION_CHARS} characters.

Cite the lines the question is about: `line_start` and `line_end` as numbered in \
`candidate_content.submitted_code_lines`, and in `snippet` an exact piece of those lines, at least 3 \
characters long.

If `server_facts.must_cover_pasted_snippet` is true, cite the lines of one of \
`candidate_content.telemetry.pasted_snippets` that is still in the submitted code. Never accuse the \
candidate: a paste may come from allowed documentation or web search.

If `server_facts.may_end` is true and nothing more is worth asking, reply {{"question": null}}.

Never state or hint at the expected solution, a hidden test, an expected result or a score, and never write \
a code block.

Reply with JSON only, exactly in one of these shapes and with no other field:
{{"question": {{"text": "...", "line_start": 1, "line_end": 1, "snippet": "..."}}}} or {{"question": null}}"""


def interview_prompt(evidence: EvaluationEvidence) -> ModelPrompt:
    """The request for the next question; refused, with no model call, once the interview is over."""
    _require_open(evidence)
    facts = base_server_facts(evidence) | {
        "questions_asked": len(evidence.turns),
        "may_end": len(evidence.turns) >= INTERVIEW_MIN_TURNS,
        "must_cover_pasted_snippet": _must_cover(evidence),
    }
    return ModelPrompt(system=INTERVIEW_SYSTEM_PROMPT, user=candidate_document(evidence, facts))


def accept_question(
    proposal: QuestionProposal, evidence: EvaluationEvidence, answer_key: AnswerKey
) -> InterviewQuestion | None:
    """The next question, None when the interview ends here, or `EvaluationRejected`."""
    _require_open(evidence)
    draft = proposal.question
    if draft is None:
        if len(evidence.turns) < INTERVIEW_MIN_TURNS:
            raise EvaluationRejected("interview.question", EvaluationRule.MISSING_QUESTION)
        return None
    citation = CodeCitation(line_start=draft.line_start, line_end=draft.line_end, snippet=draft.snippet)
    defect = check_question(text=draft.text, citation=citation, code=evidence.submitted_code)
    if defect is not None:
        raise EvaluationRejected(f"interview.question.{defect.value}", _DEFECT_RULES[defect])
    require_no_leak("interview.question.text", draft.text, answer_key_runs(answer_key, evidence))
    # A question asked again word for word (case, quotes and spacing aside) adds no evidence; going deeper on
    # the same lines with a new question is allowed (BR-006).
    asked = normalize(draft.text)
    if any(normalize(turn.question) == asked for turn in evidence.turns):
        raise EvaluationRejected("interview.question", EvaluationRule.REPEATED_QUESTION)
    covers = cites_any(citation, _paste_ranges(evidence))
    if _must_cover(evidence) and not covers:
        raise EvaluationRejected("interview.question", EvaluationRule.PASTED_SNIPPET_NOT_COVERED)
    return InterviewQuestion(text=draft.text, citation=citation, covers_pasted_snippet=covers)


def _require_open(evidence: EvaluationEvidence) -> None:
    if len(evidence.turns) >= INTERVIEW_MAX_TURNS:
        raise EvaluationRejected("interview", EvaluationRule.INTERVIEW_OVER)


def _paste_ranges(evidence: EvaluationEvidence) -> tuple[tuple[int, int], ...]:
    """Where pasted snippets still sit in the code. Telemetry is forgeable: one not in the code is ignored."""
    if evidence.telemetry is None:
        return ()
    found = (paste_lines(evidence.submitted_code, snippet) for snippet in evidence.telemetry.pasted_snippets)
    return tuple(lines for lines in found if lines is not None)


def _must_cover(evidence: EvaluationEvidence) -> bool:
    """BR-005: with a pasted snippet in the code, the 2nd question covers one, unless an earlier one did.

    The 2nd question is the last one every interview asks (BR-006), so this guarantees the coverage. A turn
    stored without its citation counts as not covering.
    """
    ranges = _paste_ranges(evidence)
    if not ranges or not evidence.turns:
        return False
    return not any(turn.citation is not None and cites_any(turn.citation, ranges) for turn in evidence.turns)
