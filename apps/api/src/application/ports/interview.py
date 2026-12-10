from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from src.application.dto.interview import InterviewContext
from src.domain.entities.interview import Interview, Question


@dataclass(frozen=True, slots=True)
class NoMoreQuestions:
    """The source has nothing more to ask, so the interview ends; only once 2 questions were asked
    (BR-006)."""

    after_invalid_output: bool = False


class QuestionOutputRejected(Exception):
    """Every AI output for the next question failed the check, the clean retry included (BR-006)."""


class NoQuestionAvailable(Exception):
    """No source could give the next question and the interview may not end yet. The answer is not stored, so
    sending it again tries again (fail closed, BR-006)."""


class InterviewNotFound(Exception):
    """No submitted assessment with that id belongs to the account."""


class InterviewConflict(Exception):
    """The stored interview changed since it was read, such as by the same answer sent twice at once."""


class QuestionSource(Protocol):
    async def next_question(
        self, interview: Interview, context: InterviewContext
    ) -> Question | NoMoreQuestions:
        """The next question for the interview as it is, or `NoMoreQuestions`. The question still goes through
        `stage_question` before it is shown."""
        ...


class InterviewContextReader(Protocol):
    async def read(self, *, account_id: UUID, assessment_id: UUID) -> InterviewContext | None:
        """The submitted assessment as the interview sees it, or None when it does not exist, is not the
        account's or was not submitted."""
        ...


class InterviewRepository(Protocol):
    async def get(self, assessment_id: UUID) -> Interview | None: ...

    async def save(self, interview: Interview, *, replacing: Interview | None) -> None:
        """Store the interview. Raises `InterviewConflict` when the stored one is no longer `replacing` (None:
        nothing stored yet)."""
        ...
