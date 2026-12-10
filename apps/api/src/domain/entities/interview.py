from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.domain.value_objects.question_origin import QuestionOrigin


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeCitation:
    """The lines of one part's submitted code a question is about, 1-based and inclusive, and a snippet that
    must appear on them (BR-006). The server checks both before the question is shown."""

    line_start: int
    line_end: int
    snippet: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class Question:
    """One interview question (BR-006). An AI question cites the code; a prepared question may not.

    `deeper_on` is the index of the answered turn it goes deeper into, or None for a base question.
    `after_invalid_output` marks a question asked after an AI output failed the check, so the grading looks at
    the answers around it closely; it never fails the candidate on its own.
    """

    part: int
    text: str = field(repr=False)
    origin: QuestionOrigin
    citation: CodeCitation | None = None
    deeper_on: int | None = None
    covers_paste: bool = False
    after_invalid_output: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Turn:
    question: Question
    answer: str | None = field(default=None, repr=False)
    answered_at: datetime | None = None


class InterviewStatus(StrEnum):
    WAITING_QUESTION = "waiting_question"
    WAITING_ANSWER = "waiting_answer"
    ENDED = "ended"


@dataclass(frozen=True, slots=True, kw_only=True)
class Interview:
    """The interview of one assessment (BR-006): its turns in order, and the next question, staged while the
    current one is open so the candidate does not wait for the AI. The rules live in
    `src.domain.policies.interview_flow`; every change returns a new value.

    `ended_after_invalid_output` marks an interview ended because the AI output kept failing the check after
    the 2nd question; like `Question.after_invalid_output`, it never fails the candidate on its own.
    """

    assessment_id: UUID
    part_count: int
    turns: tuple[Turn, ...] = ()
    staged: Question | None = None
    ended_at: datetime | None = None
    ended_after_invalid_output: bool = False

    @property
    def status(self) -> InterviewStatus:
        if self.ended_at is not None:
            return InterviewStatus.ENDED
        if self.turns and self.turns[-1].answer is None:
            return InterviewStatus.WAITING_ANSWER
        return InterviewStatus.WAITING_QUESTION
