"""Private feedback after an assessment ends (BR-015).

The model never sees the answer key: the prompt carries the hidden test counts and the validated scores only.
`accept_feedback` still checks the output against the answer key, fail closed, because a model can write
a correct query on its own. A refused feedback raises `EvaluationRejected`; asking again is the platform's,
not this module's.

The leak check and its limits are `answer_key_runs` in `evaluation_content`. Evidence quotes are exempt
from it: they must be verbatim from the candidate's own code or answers and reveal nothing new to them.
"""

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, StringConstraints

from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, ModelPrompt
from src.application.services.evaluation_content import (
    CANDIDATE_CONTENT_RULE,
    PORTUGUESE_RULE,
    Quote,
    StrictSchema,
    answer_key_runs,
    base_server_facts,
    candidate_document,
    grounding_sources,
    has_code_fence,
    require_finished_interview,
    require_grounded,
    require_no_leak,
    require_no_written_query,
)
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.value_objects.report_scores import ReportScores

Text = Annotated[str, StringConstraints(min_length=1, max_length=600, pattern=r"\S")]


class FeedbackPoint(StrictSchema):
    text: Text
    evidence: Quote


Points = Annotated[tuple[FeedbackPoint, ...], Field(min_length=1, max_length=5)]
# Empty when there is nothing to say, as after a perfect assessment: requiring an entry left it with no
# feedback at all, or with an invented mistake. `accept_feedback` refuses it empty when a hidden test failed.
PointsOrNone = Annotated[tuple[FeedbackPoint, ...], Field(max_length=5)]


class FeedbackProposal(StrictSchema):
    strengths: Points
    mistakes: PointsOrNone
    improvements: PointsOrNone
    recommendations: Annotated[tuple[Text, ...], Field(min_length=1, max_length=5)]


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateFeedback:
    """Feedback that passed every check. Private to the assessment's account, never on the public page.

    BR-009 and BR-015: it is not part of any certificate or public contract.
    """

    strengths: tuple[FeedbackPoint, ...]
    mistakes: tuple[FeedbackPoint, ...]
    improvements: tuple[FeedbackPoint, ...]
    recommendations: tuple[str, ...]


FEEDBACK_SYSTEM_PROMPT = f"""You write private feedback for a candidate whose attest.ai assessment has ended.

{CANDIDATE_CONTENT_RULE}

{PORTUGUESE_RULE}

Write four parts, each with 1 to 5 entries, in plain prose:
- strengths: what the candidate did well.
- mistakes: what went wrong.
- improvements: what to do differently.
- recommendations: topics to study next.
Each strength, mistake and improvement has an `evidence` quote copied verbatim from \
`candidate_content.submitted_code` or from an interview `answer`, that the entry is about.
When `server_facts` shows every hidden test passed and nothing went wrong in the code or the answers, \
`mistakes`, `improvements` or both may be an empty list: never invent a problem to fill them. Otherwise \
neither is empty.
Stay consistent with the scores in `server_facts`.

Never write code, a query, a code block or a corrected version of the candidate's code. Never state the \
expected solution, a hidden test or an expected result: the candidate will take a new challenge and must \
learn, not memorize.

Reply with JSON only, exactly in this shape and with no other field:
{{"strengths": [{{"text": "...", "evidence": "..."}}], "mistakes": [{{"text": "...", "evidence": "..."}}], \
"improvements": [{{"text": "...", "evidence": "..."}}], "recommendations": ["..."]}}"""


def feedback_prompt(evidence: EvaluationEvidence, scores: ReportScores) -> ModelPrompt:
    """Needs the accepted scores: feedback follows grading, so it can stay consistent with it."""
    require_finished_interview(evidence)
    facts = base_server_facts(evidence) | {
        "technical_score": scores.technical_score,
        "reasoning_score": scores.reasoning_score,
        "independence_score": scores.independence_score,
    }
    return ModelPrompt(system=FEEDBACK_SYSTEM_PROMPT, user=candidate_document(evidence, facts))


def accept_feedback(
    proposal: FeedbackProposal, evidence: EvaluationEvidence, answer_key: AnswerKey
) -> CandidateFeedback:
    require_finished_interview(evidence)
    sources = grounding_sources(evidence)
    secret_runs = answer_key_runs(answer_key, evidence)
    for part, points in (
        ("strengths", proposal.strengths),
        ("mistakes", proposal.mistakes),
        ("improvements", proposal.improvements),
    ):
        if not points and evidence.tests.passed < evidence.tests.total:
            raise EvaluationRejected(f"feedback.{part}", EvaluationRule.MISSING_ENTRY)
        require_grounded(f"feedback.{part}", tuple(point.evidence for point in points), sources)
        for point in points:
            _require_clean(f"feedback.{part}", point.text, secret_runs)
            if has_code_fence(point.evidence):
                raise EvaluationRejected(f"feedback.{part}", EvaluationRule.CODE_BLOCK)
    for text in proposal.recommendations:
        _require_clean("feedback.recommendations", text, secret_runs)
    return CandidateFeedback(
        strengths=proposal.strengths,
        mistakes=proposal.mistakes,
        improvements=proposal.improvements,
        recommendations=proposal.recommendations,
    )


def _require_clean(part: str, text: str, secret_runs: frozenset[tuple[str, ...]]) -> None:
    if has_code_fence(text):
        raise EvaluationRejected(part, EvaluationRule.CODE_BLOCK)
    require_no_written_query(part, text)
    require_no_leak(part, text, secret_runs)
