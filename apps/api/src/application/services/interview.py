"""The next Socratic question of an interview (BR-005, BR-006), proposed by the AI and checked by the server.

One call proposes one question from the interview so far. `accept_question` checks what a schema cannot: the
question cites the submitted code, covers a pasted snippet by the 2nd question when one is in the code, and
reveals no part of the answer key. It drives no turn, stores nothing and keeps no state: orchestration is
D-09, outside this module. Nothing here retries, falls back or calls a provider: that is the platform's.
"""

from dataclasses import dataclass
from typing import Annotated

from pydantic import StringConstraints

from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, ModelPrompt
from src.application.services.evaluation_content import (
    CANDIDATE_CONTENT_RULE,
    INTERVIEW_MAX_TURNS,
    INTERVIEW_MIN_TURNS,
    QUOTE_MIN_LENGTH,
    Quote,
    StrictSchema,
    answer_key_runs,
    base_server_facts,
    candidate_document,
    normalize,
    require_grounded,
    require_no_leak,
)
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule

QuestionText = Annotated[str, StringConstraints(min_length=10, max_length=500, pattern=r"\S")]


class QuestionDraft(StrictSchema):
    text: QuestionText
    cites: Quote


class QuestionProposal(StrictSchema):
    """`question` is null only when the AI has nothing more to ask, allowed after the 2nd answer (BR-006)."""

    question: QuestionDraft | None


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewQuestion:
    text: str
    cites: str
    covers_pasted_snippet: bool


INTERVIEW_SYSTEM_PROMPT = f"""You are the interviewer in a Socratic technical interview of attest.ai. The \
candidate has submitted a solution to the challenge in `server_facts`, on the track named there.

{CANDIDATE_CONTENT_RULE}

Ask one question about a concrete decision in `candidate_content.submitted_code`, such as why one construct \
and not another on a given line. Never a generic question about the track. If the last answer was vague, you \
may go deeper into it. In `cites`, copy verbatim the snippet of the submitted code the question is about.

If `server_facts.must_cover_pasted_snippet` is true, the question must be about one of \
`candidate_content.telemetry.pasted_snippets` that appears in the submitted code, and `cites` must be that \
snippet. Never accuse the candidate: a paste may come from allowed documentation or web search.

If `server_facts.may_end` is true and you have nothing more to ask, reply {{"question": null}}.

Never state or hint at the expected solution, a hidden test or an expected result, and never write a code \
block.

Reply with JSON only, exactly in one of these shapes and with no other field:
{{"question": {{"text": "...", "cites": "..."}}}} or {{"question": null}}"""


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
    # BR-006: the question cites the submitted code, not an answer, a question or telemetry.
    require_grounded("interview.question.cites", (draft.cites,), (normalize(evidence.submitted_code),))
    require_no_leak("interview.question.text", draft.text, answer_key_runs(answer_key, evidence))
    covers = _covers(draft.cites, draft.text, _pasted_in_code(evidence))
    if _must_cover(evidence) and not covers:
        raise EvaluationRejected("interview.question", EvaluationRule.PASTED_SNIPPET_NOT_COVERED)
    return InterviewQuestion(text=draft.text, cites=draft.cites, covers_pasted_snippet=covers)


def _require_open(evidence: EvaluationEvidence) -> None:
    if len(evidence.turns) >= INTERVIEW_MAX_TURNS:
        raise EvaluationRejected("interview", EvaluationRule.INTERVIEW_OVER)


def _pasted_in_code(evidence: EvaluationEvidence) -> tuple[str, ...]:
    """Pasted snippets still in the submitted code. Telemetry is forgeable: one not in the code is ignored."""
    if evidence.telemetry is None:
        return ()
    code = normalize(evidence.submitted_code)
    snippets = (normalize(snippet) for snippet in evidence.telemetry.pasted_snippets)
    return tuple(s for s in snippets if len(s) >= QUOTE_MIN_LENGTH and s in code)


def _covers(cites: str, text: str, snippets: tuple[str, ...]) -> bool:
    cited, asked = normalize(cites), normalize(text)
    return any(s in cited or s in asked for s in snippets)


def _must_cover(evidence: EvaluationEvidence) -> bool:
    """BR-005: with a pasted snippet in the code, the 2nd question covers one, unless an earlier one did.

    The 2nd question is the last one every interview asks (BR-006), so this guarantees the coverage.
    """
    snippets = _pasted_in_code(evidence)
    if not snippets or not evidence.turns:
        return False
    return not any(_covers(turn.cites or "", turn.question, snippets) for turn in evidence.turns)
