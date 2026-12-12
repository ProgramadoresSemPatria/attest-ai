"""The AI steps of an assessment after submission: each interview question, the report and the feedback.

Each step is one AI operation (BR-006, BR-007, BR-015): the prompt is built first (a caller-side refusal, such
as an unfinished interview, makes no request), then the platform asks the providers in the ADR 0001 order,
validates their output against the step's strict schema and runs the step's semantic check on it, then the
accepted value is returned. A model-side refusal becomes `AiOutputRejected`, so the platform asks again
within the same operation's deadline and request budget; a caller-side refusal propagates as
`EvaluationRejected` with no further request. This module runs no loop of its own. When no provider gives a
valid answer the platform raises `AiUnavailable`, and the caller leaves the assessment pending (BR-006).
Nothing here stores, schedules or decides eligibility.
"""

import re
from collections.abc import Callable

from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, ModelPrompt
from src.application.ports.ai import AiOutputRejected, ModelsFor
from src.application.services.ai_output import OutputCheck, validated_any
from src.application.services.evaluation_content import StrictSchema
from src.application.services.feedback import (
    CandidateFeedback,
    FeedbackProposal,
    accept_feedback,
    feedback_prompt,
)
from src.application.services.grading import AiScores, GradingProposal, accept_grading, grading_prompt
from src.application.services.interview import (
    InterviewQuestion,
    QuestionProposal,
    accept_question,
    interview_prompt,
)
from src.domain.exceptions.evaluation import EvaluationRejected
from src.domain.value_objects.report_scores import ReportScores

_NOT_IDENTIFIER = re.compile(r"[^A-Za-z0-9_]")


class AssessmentEvaluation:
    def __init__(self, *, questions: ModelsFor, grading: ModelsFor, feedback: ModelsFor) -> None:
        """The guarded providers for each step, in its ADR 0001 order: Groq first for questions, Gemini
        first for grading and feedback."""
        self._questions = questions
        self._grading = grading
        self._feedback = feedback

    async def next_question(
        self, assessment_id: str, evidence: EvaluationEvidence, answer_key: AnswerKey
    ) -> InterviewQuestion:
        """The next AI question about the submitted code (BR-006); how many are asked is the caller's."""
        prompt = interview_prompt(evidence)
        check = regenerating(QuestionProposal, lambda p: accept_question(p, evidence, answer_key))
        proposal = await _structured(self._questions, assessment_id, prompt, QuestionProposal, check)
        return accept_question(proposal, evidence, answer_key)

    async def grade(self, assessment_id: str, evidence: EvaluationEvidence) -> AiScores:
        """The reasoning and Independence scores of a finished interview (BR-007); `grade()` weighs them."""
        prompt = grading_prompt(evidence)
        check = regenerating(GradingProposal, lambda p: accept_grading(p, evidence))
        proposal = await _structured(self._grading, assessment_id, prompt, GradingProposal, check)
        return accept_grading(proposal, evidence)

    async def write_feedback(
        self,
        assessment_id: str,
        evidence: EvaluationEvidence,
        scores: ReportScores,
        answer_key: AnswerKey,
    ) -> CandidateFeedback:
        """Private feedback consistent with the accepted scores (BR-015)."""
        prompt = feedback_prompt(evidence, scores)
        check = regenerating(FeedbackProposal, lambda p: accept_feedback(p, evidence, answer_key))
        proposal = await _structured(self._feedback, assessment_id, prompt, FeedbackProposal, check)
        return accept_feedback(proposal, evidence, answer_key)


def regenerating[P: StrictSchema](_schema: type[P], accept: Callable[[P], object]) -> OutputCheck[P]:
    """The platform's semantic check for one step: `accept` refusing for the model's fault asks again.

    Only a regenerable `EvaluationRejected` becomes `AiOutputRejected`, whose reason (part and rule, both
    fixed names in this code) is logged; a caller-side refusal propagates unchanged and stops the operation.
    """

    def check(proposal: P) -> None:
        try:
            accept(proposal)
        except EvaluationRejected as refused:
            if not refused.rule.regenerable:
                raise
            reason = _NOT_IDENTIFIER.sub("_", f"{refused.part}__{refused.rule.value}")[:63]
            raise AiOutputRejected(reason) from None

    return check


async def _structured[P: StrictSchema](
    models_for: ModelsFor, assessment_id: str, prompt: ModelPrompt, schema: type[P], check: OutputCheck[P]
) -> P:
    # The one call into the AI platform: its operation bounds every request, retry, regeneration and fallback.
    return await validated_any(models_for(assessment_id), prompt.system, prompt.user, schema, check=check)
