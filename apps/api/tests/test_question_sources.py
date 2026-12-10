"""BR-006: where the next interview question comes from. The AI first; a Blueprint's prepared question only
when no AI provider is available, or when even the clean retry failed before 2 questions were asked."""

from dataclasses import replace
from uuid import uuid4

import pytest

from src.application.ports.ai import AiUnavailable
from src.application.ports.interview import NoMoreQuestions, NoQuestionAvailable, QuestionOutputRejected
from src.application.services.question_sources import FallbackQuestionSource, PreparedQuestionSource
from src.domain.entities.interview import Interview, Question
from src.domain.policies.interview_flow import ask_staged, record_answer, stage_question
from src.domain.value_objects.question_origin import QuestionOrigin
from tests.interview_fakes import AT_NOON, ScriptedSource, ai_question, context

pytestmark = pytest.mark.anyio


def _asked(*questions: Question, last_open: bool = False, part_count: int = 3) -> Interview:
    interview = Interview(assessment_id=uuid4(), part_count=part_count)
    for index, question in enumerate(questions, start=1):
        interview = ask_staged(stage_question(interview, question))
        if not (last_open and index == len(questions)):
            interview = record_answer(interview, turn=index - 1, text="An answer.", at=AT_NOON)
    return interview


async def test_br006_a_prepared_question_targets_the_least_asked_part_and_never_repeats() -> None:
    source = PreparedQuestionSource()
    first = await source.next_question(_asked(), context())
    assert isinstance(first, Question)
    assert first == Question(part=1, text="Prepared question A of part 1?", origin=QuestionOrigin.PREPARED)

    assert await source.next_question(_asked(first), context()) == replace(
        first, part=2, text="Prepared question A of part 2?"
    )
    one_part = _asked(first, part_count=1)
    assert await source.next_question(one_part, context()) == replace(
        first, text="Prepared question B of part 1?"
    )


async def test_br005_a_prepared_question_ignores_the_paste() -> None:
    pasted = context(pasted={3: ("LEFT JOIN users",)})
    question = await PreparedQuestionSource().next_question(_asked(), pasted)
    assert isinstance(question, Question)
    assert question.part == 1


async def test_br006_without_prepared_questions_left_the_interview_ends_or_nothing_is_available() -> None:
    bare = replace(context(), parts=tuple(replace(part, prepared_questions=()) for part in context().parts))
    with pytest.raises(NoQuestionAvailable):
        await PreparedQuestionSource().next_question(_asked(ai_question(1)), bare)
    two = _asked(ai_question(1), ai_question(2))
    assert await PreparedQuestionSource().next_question(two, bare) == NoMoreQuestions()


async def test_br006_the_ai_question_is_used_when_the_ai_answers() -> None:
    ai = ScriptedSource(lambda _: ai_question(1))
    source = FallbackQuestionSource(ai=ai, prepared=PreparedQuestionSource())
    assert await source.next_question(_asked(), context()) == ai_question(1)


@pytest.mark.parametrize("ai_on", [True, False])
async def test_br006_with_no_ai_provider_available_a_prepared_question_is_asked(ai_on: bool) -> None:
    ai = ScriptedSource(lambda _: AiUnavailable("both providers down"))
    source = FallbackQuestionSource(ai=ai if ai_on else None, prepared=PreparedQuestionSource())
    question = await source.next_question(_asked(), context())
    assert isinstance(question, Question)
    assert question.origin is QuestionOrigin.PREPARED
    assert not question.after_invalid_output


async def test_br006_rejected_ai_output_before_two_questions_falls_back_to_a_prepared_question() -> None:
    ai = ScriptedSource(lambda _: QuestionOutputRejected())
    source = FallbackQuestionSource(ai=ai, prepared=PreparedQuestionSource())
    question = await source.next_question(_asked(ai_question(1), last_open=True), context())
    assert isinstance(question, Question)
    assert question.origin is QuestionOrigin.PREPARED
    assert question.after_invalid_output


async def test_br006_rejected_ai_output_after_two_questions_ends_without_a_prepared_question() -> None:
    ai = ScriptedSource(lambda _: QuestionOutputRejected())
    source = FallbackQuestionSource(ai=ai, prepared=PreparedQuestionSource())
    two = _asked(ai_question(1), ai_question(2), last_open=True)
    assert await source.next_question(two, context()) == NoMoreQuestions(after_invalid_output=True)
