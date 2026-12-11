"""The AI steps of an assessment after submission: each interview question, the report and the feedback.

Each step is one AI operation (BR-006, BR-007, BR-015): the prompt is built first (a caller-side refusal, such
as an unfinished interview, makes no request), then the platform asks the providers in the ADR 0001 order and
validates their output against the step's schema with its semantic check bound in (`semantic_schema`), then
the accepted value is returned. Invalid or ungrounded output is requested again by the platform within its
limits, never by this module; when no provider gives a valid answer the platform raises `AiUnavailable`, and
the caller leaves the assessment pending (BR-006). Nothing here stores, schedules or decides eligibility.
"""

from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, ModelPrompt
from src.application.ports.ai import ModelsFor
from src.application.services.ai_output import validated_any
from src.application.services.evaluation_content import StrictSchema, semantic_schema
from src.application.services.feedback import (
    CandidateFeedback,
    FeedbackProposal,
    accept_feedback,
    feedback_prompt,
)
from src.application.services.grading import GradingProposal, accept_grading, grading_prompt
from src.application.services.interview import (
    InterviewQuestion,
    QuestionProposal,
    accept_question,
    interview_prompt,
)
from src.domain.value_objects.report_scores import ReportScores


class AssessmentEvaluation:
    def __init__(self, *, questions: ModelsFor, grading: ModelsFor, feedback: ModelsFor) -> None:
        """The guarded providers for each step, in its ADR 0001 order: Groq first for questions, Gemini
        first for grading and feedback."""
        self._questions = questions
        self._grading = grading
        self._feedback = feedback

    async def next_question(
        self, assessment_id: str, evidence: EvaluationEvidence, answer_key: AnswerKey
    ) -> InterviewQuestion | None:
        """The next question, or None when the AI ends the interview after the 2nd answer (BR-006)."""
        prompt = interview_prompt(evidence)
        schema = semantic_schema(QuestionProposal, lambda p: accept_question(p, evidence, answer_key))
        proposal = await _structured(self._questions, assessment_id, prompt, schema)
        return accept_question(proposal, evidence, answer_key)

    async def grade(self, assessment_id: str, evidence: EvaluationEvidence) -> ReportScores:
        """The three authoritative scores of a finished interview (BR-007). No weight or pass: D-03."""
        prompt = grading_prompt(evidence)
        schema = semantic_schema(GradingProposal, lambda p: accept_grading(p, evidence))
        proposal = await _structured(self._grading, assessment_id, prompt, schema)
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
        schema = semantic_schema(FeedbackProposal, lambda p: accept_feedback(p, evidence, answer_key))
        proposal = await _structured(self._feedback, assessment_id, prompt, schema)
        return accept_feedback(proposal, evidence, answer_key)


async def _structured[P: StrictSchema](
    models_for: ModelsFor, assessment_id: str, prompt: ModelPrompt, schema: type[P]
) -> P:
    # The one call into the AI platform. When its `complete_structured` lands (one deadline and request
    # budget per operation, ai_operation), it replaces `validated_any` here and nowhere else.
    return await validated_any(models_for(assessment_id), prompt.system, prompt.user, schema)
