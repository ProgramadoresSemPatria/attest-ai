"""The BR-006 interview (ADR 0009): the first question on start, then one answer at a time.

Each next question is written in a task of this process while the candidate answers the current one, from the
answers already given. An answer waits for it at most `wait_seconds`, then gets a prepared question. On
another instance, or after a restart, the answer finds no task and waits for a fresh question up to the same
limit. Every write happens in a request, never in the task, so the stored interview has one writer per step.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from src.application.dto.interview import InterviewContext
from src.application.ports.interview import (
    InterviewContextReader,
    InterviewNotFound,
    InterviewRepository,
    NoMoreQuestions,
    QuestionSource,
)
from src.domain.entities.interview import Interview, InterviewStatus, Question
from src.domain.policies.interview_flow import (
    ANSWER_MAX_CHARS,
    ask_staged,
    end,
    next_slot,
    record_answer,
    stage_question,
)
from src.utils.time import utc_now

type NextQuestion = Question | NoMoreQuestions


def _mark_retrieved(task: asyncio.Task[NextQuestion]) -> None:
    """A task nobody awaits (the candidate left) must not log its exception."""
    if not task.cancelled():
        task.exception()


class InterviewUseCases:
    """One instance per process: it holds the questions being written."""

    def __init__(
        self,
        *,
        contexts: InterviewContextReader,
        interviews: InterviewRepository,
        questions: QuestionSource,
        prepared: QuestionSource,
        wait_seconds: float,
        answer_max_chars: int = ANSWER_MAX_CHARS,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._contexts = contexts
        self._interviews = interviews
        self._questions = questions
        self._prepared = prepared
        self._wait_seconds = wait_seconds
        self._answer_max_chars = answer_max_chars
        self._clock = clock
        self._writing: dict[UUID, tuple[int, asyncio.Task[NextQuestion]]] = {}

    async def start(self, *, account_id: UUID, assessment_id: UUID) -> Interview:
        """Ask the first question, which comes back in the submission response; the same interview when it was
        already started. The first question has no prepared fallback on time: it waits for the provider."""
        context = await self._context(account_id, assessment_id)
        stored = await self._interviews.get(assessment_id)
        if stored is not None:
            return stored
        interview = Interview(assessment_id=assessment_id, part_count=len(context.parts))
        interview = self._advance(interview, context, await self._questions.next_question(interview, context))
        await self._interviews.save(interview, replacing=None)
        self._write_next(interview, context)
        return interview

    async def respond(self, *, account_id: UUID, assessment_id: UUID, turn: int, text: str) -> Interview:
        """Record the answer and show the next question, or end the interview. Nothing is graded here."""
        context = await self._context(account_id, assessment_id)
        stored = await self._interviews.get(assessment_id)
        if stored is None:
            raise InterviewNotFound
        interview = record_answer(
            stored, turn=turn, text=text, at=self._clock(), max_chars=self._answer_max_chars
        )
        if interview.status is InterviewStatus.WAITING_QUESTION:
            interview = self._advance(interview, context, await self._next(interview, context))
        if interview.status is InterviewStatus.ENDED:
            self._drop_writing(assessment_id)
        if interview != stored:
            await self._interviews.save(interview, replacing=stored)
        self._write_next(interview, context)
        return interview

    async def _context(self, account_id: UUID, assessment_id: UUID) -> InterviewContext:
        context = await self._contexts.read(account_id=account_id, assessment_id=assessment_id)
        if context is None:
            raise InterviewNotFound
        return context

    def _advance(self, interview: Interview, context: InterviewContext, outcome: NextQuestion) -> Interview:
        if isinstance(outcome, NoMoreQuestions):
            return end(interview, at=self._clock(), after_invalid_output=outcome.after_invalid_output)
        return ask_staged(stage_question(interview, outcome, paste_parts=context.paste_parts))

    async def _next(self, interview: Interview, context: InterviewContext) -> NextQuestion:
        answered_turn = len(interview.turns) - 1
        writing = self._writing.pop(interview.assessment_id, None)
        task = None
        if writing is not None:
            turn, task = writing
            if turn != answered_turn:
                task.cancel()
                task = None
        if task is None:
            task = self._spawn(interview, context)
        try:
            return await asyncio.wait_for(task, self._wait_seconds)
        except TimeoutError:
            return await self._prepared.next_question(interview, context)

    def _write_next(self, interview: Interview, context: InterviewContext) -> None:
        if interview.status is not InterviewStatus.WAITING_ANSWER or next_slot(interview) is None:
            return
        open_turn = len(interview.turns) - 1
        writing = self._writing.get(interview.assessment_id)
        if writing is not None:
            if writing[0] == open_turn:
                return
            writing[1].cancel()
        self._writing[interview.assessment_id] = (open_turn, self._spawn(interview, context))

    def _spawn(self, interview: Interview, context: InterviewContext) -> asyncio.Task[NextQuestion]:
        task = asyncio.create_task(self._questions.next_question(interview, context))
        task.add_done_callback(_mark_retrieved)
        return task

    def _drop_writing(self, assessment_id: UUID) -> None:
        writing = self._writing.pop(assessment_id, None)
        if writing is not None:
            writing[1].cancel()
