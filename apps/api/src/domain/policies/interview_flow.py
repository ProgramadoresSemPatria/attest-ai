"""The turns of the BR-006 interview, decided by the server only (ADR 0009).

2 to 3 base questions spread over the parts, plus at most 1 deeper question into an answered base question,
so never more than 4. The next question is staged while the current one is open, so a deeper question comes
two questions after the answer it is about. Nothing here grades: grading runs after the interview (BR-007).
"""

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime

from src.domain.entities.interview import Interview, InterviewStatus, Question, Turn
from src.domain.exceptions.interview import InterviewRefused, InterviewRule
from src.domain.value_objects.question_origin import QuestionOrigin

MIN_QUESTIONS = 2
MAX_BASE_QUESTIONS = 3
MAX_DEEPER_QUESTIONS = 1
MAX_QUESTIONS = MAX_BASE_QUESTIONS + MAX_DEEPER_QUESTIONS
ANSWER_MAX_CHARS = 2000


@dataclass(frozen=True, slots=True)
class NextSlot:
    """What the next question may be.

    `parts`: the parts a base question may target, empty when no base question is allowed.
    `deeper_on`: the answered base turns a deeper question may go into.
    `may_end`: the AI may say it has nothing more to ask instead.
    `must_cover_paste`: an AI base question must cite a pasted snippet on one of `parts` (BR-005).
    """

    parts: frozenset[int]
    deeper_on: frozenset[int]
    may_end: bool
    must_cover_paste: bool

    @property
    def base_allowed(self) -> bool:
        return bool(self.parts)


def _questions(interview: Interview) -> list[Question]:
    """Every question counted toward the caps: the turns and the staged one."""
    asked = [turn.question for turn in interview.turns]
    return [*asked, interview.staged] if interview.staged else asked


def next_slot(interview: Interview, *, paste_parts: frozenset[int] = frozenset()) -> NextSlot | None:
    """The slot for the next question, counting the open and the staged ones, or None when nothing more may be
    asked. `paste_parts` are the parts whose submitted code holds a pasted snippet (BR-005)."""
    if interview.ended_at is not None or interview.staged is not None:
        return None
    questions = _questions(interview)
    base = [question for question in questions if question.deeper_on is None]
    deeper_used = len(questions) - len(base)
    deeper_left = deeper_used < MAX_DEEPER_QUESTIONS
    if len(questions) >= MAX_QUESTIONS or (len(base) >= MAX_BASE_QUESTIONS and not deeper_left):
        return None

    parts: frozenset[int] = frozenset()
    must_cover_paste = False
    if len(base) < MAX_BASE_QUESTIONS:
        asked_per_part = Counter(question.part for question in base)
        fewest = min(asked_per_part[part] for part in range(1, interview.part_count + 1))
        parts = frozenset(p for p in range(1, interview.part_count + 1) if asked_per_part[p] == fewest)
        must_cover_paste = bool(paste_parts) and not any(question.covers_paste for question in questions)
        if must_cover_paste:
            # The paste comes first; when the spread points elsewhere, the paste still wins (BR-005).
            parts = (parts & paste_parts) or paste_parts

    deeper_on: frozenset[int] = frozenset()
    if deeper_left:
        deeper_on = frozenset(
            index
            for index, turn in enumerate(interview.turns)
            if turn.answer is not None and turn.question.deeper_on is None
        )
    return NextSlot(
        parts=parts,
        deeper_on=deeper_on,
        may_end=len(questions) >= MIN_QUESTIONS,
        must_cover_paste=must_cover_paste,
    )


def stage_question(
    interview: Interview, question: Question, *, paste_parts: frozenset[int] = frozenset()
) -> Interview:
    """Stage the next question, written while the current one is open. Refused when it breaks the caps, the
    spread over the parts, the deeper-question rule or the BR-005 paste rule."""
    if interview.ended_at is not None:
        raise InterviewRefused(InterviewRule.ENDED)
    if interview.staged is not None:
        raise InterviewRefused(InterviewRule.ALREADY_STAGED)
    # A prepared question cannot target a paste, so only the spread over the parts applies to it.
    prepared = question.origin is QuestionOrigin.PREPARED
    slot = next_slot(interview, paste_parts=frozenset() if prepared else paste_parts)
    if slot is None:
        raise InterviewRefused(InterviewRule.OVER_CAP)
    if not 1 <= question.part <= interview.part_count:
        raise InterviewRefused(InterviewRule.PART_NOT_ALLOWED)
    if not prepared and question.citation is None:
        raise InterviewRefused(InterviewRule.CITATION_MISSING)

    if question.deeper_on is not None:
        if question.deeper_on not in slot.deeper_on:
            raise InterviewRefused(InterviewRule.DEEPER_NOT_ALLOWED)
        if question.part != interview.turns[question.deeper_on].question.part:
            raise InterviewRefused(InterviewRule.PART_NOT_ALLOWED)
    else:
        if not slot.base_allowed:
            raise InterviewRefused(InterviewRule.OVER_CAP)
        if question.part not in slot.parts:
            raise InterviewRefused(InterviewRule.PART_NOT_ALLOWED)
        if slot.must_cover_paste and not question.covers_paste:
            raise InterviewRefused(InterviewRule.MISSES_PASTE)
    return replace(interview, staged=question)


def ask_staged(interview: Interview) -> Interview:
    """Show the staged question: it becomes the open turn. Only once the current question was answered."""
    if interview.ended_at is not None:
        raise InterviewRefused(InterviewRule.ENDED)
    if interview.status is InterviewStatus.WAITING_ANSWER:
        raise InterviewRefused(InterviewRule.QUESTION_OPEN)
    if interview.staged is None:
        raise InterviewRefused(InterviewRule.NOTHING_STAGED)
    return replace(interview, turns=(*interview.turns, Turn(question=interview.staged)), staged=None)


def record_answer(
    interview: Interview, *, turn: int, text: str, at: datetime, max_chars: int = ANSWER_MAX_CHARS
) -> Interview:
    """Record the answer to the open turn, kept as the text sent: it is candidate content, never an
    instruction and never run (BR-006). The same answer sent again to the same turn is a no-op, even after the
    next question was shown or the interview ended. The answer that reaches the cap ends the interview."""
    last = len(interview.turns) - 1
    if 0 <= turn <= last and interview.turns[turn].answer == text:
        return interview
    if interview.ended_at is not None:
        raise InterviewRefused(InterviewRule.ENDED)
    if last < 0:
        raise InterviewRefused(InterviewRule.NO_OPEN_QUESTION)
    if turn != last:
        raise InterviewRefused(InterviewRule.STALE_TURN)
    if interview.turns[last].answer is not None:
        raise InterviewRefused(InterviewRule.ALREADY_ANSWERED)
    if not text.strip():
        raise InterviewRefused(InterviewRule.ANSWER_EMPTY)
    if len(text) > max_chars:
        raise InterviewRefused(InterviewRule.ANSWER_TOO_LONG)

    answered = replace(interview.turns[last], answer=text, answered_at=at)
    interview = replace(interview, turns=(*interview.turns[:last], answered))
    if interview.staged is None and next_slot(interview) is None:
        interview = replace(interview, ended_at=at)
    return interview


def end(interview: Interview, *, at: datetime, after_invalid_output: bool = False) -> Interview:
    """End the interview when the AI has nothing more to ask, or when its output keeps failing the check after
    the 2nd question (BR-006). Never with a question open, and never before 2 questions were answered."""
    if interview.ended_at is not None:
        raise InterviewRefused(InterviewRule.ENDED)
    if interview.status is InterviewStatus.WAITING_ANSWER:
        raise InterviewRefused(InterviewRule.QUESTION_OPEN)
    if len(interview.turns) < MIN_QUESTIONS:
        raise InterviewRefused(InterviewRule.TOO_EARLY_TO_END)
    return replace(interview, ended_at=at, staged=None, ended_after_invalid_output=after_invalid_output)
