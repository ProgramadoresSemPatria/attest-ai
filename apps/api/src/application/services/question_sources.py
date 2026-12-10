"""Where the next interview question comes from (BR-006): the AI first, a Blueprint's prepared question only
when no AI provider is available or when even the clean retry failed before 2 questions were asked."""

from dataclasses import replace

from src.application.dto.interview import InterviewContext
from src.application.ports.ai import AiUnavailable
from src.application.ports.interview import (
    NoMoreQuestions,
    NoQuestionAvailable,
    QuestionOutputRejected,
    QuestionSource,
)
from src.domain.entities.interview import Interview, Question
from src.domain.policies.interview_flow import MIN_QUESTIONS, next_slot
from src.domain.value_objects.question_origin import QuestionOrigin


class PreparedQuestionSource:
    """The first prepared question not asked yet, on the first part the spread allows. It calls no provider
    and cites no code, so the BR-005 paste rule does not apply to it."""

    async def next_question(
        self, interview: Interview, context: InterviewContext
    ) -> Question | NoMoreQuestions:
        slot = next_slot(interview)
        if slot is None:
            return NoMoreQuestions()
        asked = {turn.question.text for turn in interview.turns}
        for part in sorted(slot.parts):
            for text in context.evidence(part).prepared_questions:
                if text not in asked:
                    return Question(part=part, text=text, origin=QuestionOrigin.PREPARED)
        if slot.may_end:
            return NoMoreQuestions()
        raise NoQuestionAvailable


class FallbackQuestionSource:
    def __init__(self, *, ai: QuestionSource | None, prepared: QuestionSource) -> None:
        self._ai = ai
        self._prepared = prepared

    async def next_question(
        self, interview: Interview, context: InterviewContext
    ) -> Question | NoMoreQuestions:
        if self._ai is None:
            return await self._prepared.next_question(interview, context)
        try:
            return await self._ai.next_question(interview, context)
        except AiUnavailable:
            return await self._prepared.next_question(interview, context)
        except QuestionOutputRejected:
            if len(interview.turns) >= MIN_QUESTIONS:
                return NoMoreQuestions(after_invalid_output=True)
            outcome = await self._prepared.next_question(interview, context)
            return replace(outcome, after_invalid_output=True)
