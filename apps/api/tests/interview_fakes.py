"""In-memory stand-ins for the interview ports, shared by the interview tests. No AI, database or network."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from src.application.dto.interview import InterviewContext, PartEvidence
from src.application.ports.interview import InterviewConflict, NoMoreQuestions
from src.domain.entities.interview import CodeCitation, Interview, Question
from src.domain.value_objects.question_origin import QuestionOrigin
from src.domain.value_objects.track import Track

AT_NOON = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

PART_CODE = {
    1: "SELECT id,\n       ROW_NUMBER() OVER (PARTITION BY id ORDER BY ts) AS rn\nFROM events",
    2: "SELECT customer_id, SUM(amount)\nFROM orders\nWHERE status = 'paid'\nGROUP BY customer_id",
    3: "SELECT *\nFROM sessions\nLEFT JOIN users ON users.id = sessions.user_id",
}


def context(*, pasted: dict[int, tuple[str, ...]] | None = None) -> InterviewContext:
    pasted = pasted or {}
    return InterviewContext(
        track=Track.DATA_ENGINEER,
        parts=tuple(
            PartEvidence(
                part=part,
                statement=f"Statement of part {part}.",
                code=code,
                visible_tests_pass=part != 3,
                hidden_tests_failed=1 if part == 3 else 0,
                pasted=pasted.get(part, ()),
                prepared_questions=(
                    f"Prepared question A of part {part}?",
                    f"Prepared question B of part {part}?",
                ),
            )
            for part, code in PART_CODE.items()
        ),
        tab_switches=2,
        seconds_spent=1800,
    )


def ai_question(part: int, *, deeper_on: int | None = None, covers_paste: bool = False) -> Question:
    first_line = PART_CODE[part].splitlines()[0]
    return Question(
        part=part,
        text=f"Why this choice on part {part}?",
        origin=QuestionOrigin.AI,
        citation=CodeCitation(line_start=1, line_end=1, snippet=first_line),
        deeper_on=deeper_on,
        covers_paste=covers_paste,
    )


class Contexts:
    def __init__(self, owner: UUID, assessment_id: UUID, value: InterviewContext) -> None:
        self._key = (owner, assessment_id)
        self._value = value

    async def read(self, *, account_id: UUID, assessment_id: UUID) -> InterviewContext | None:
        return self._value if (account_id, assessment_id) == self._key else None


class Interviews:
    def __init__(self) -> None:
        self.stored: dict[UUID, Interview] = {}
        self.saves = 0

    async def get(self, assessment_id: UUID) -> Interview | None:
        return self.stored.get(assessment_id)

    async def save(self, interview: Interview, *, replacing: Interview | None) -> None:
        if self.stored.get(interview.assessment_id) != replacing:
            raise InterviewConflict
        self.stored[interview.assessment_id] = interview
        self.saves += 1


Outcome = Question | NoMoreQuestions | Exception
Script = Callable[[Interview], Outcome]


class ScriptedSource:
    """A question source answering from a script of the interview it is given. `gate`, when set, holds every
    call until it is opened, like an AI that is still writing."""

    def __init__(self, script: Script, *, gate: asyncio.Event | None = None) -> None:
        self._script = script
        self.gate = gate
        self.seen: list[Interview] = []

    async def next_question(
        self, interview: Interview, context: InterviewContext
    ) -> Question | NoMoreQuestions:
        self.seen.append(interview)
        if self.gate is not None:
            await self.gate.wait()
        outcome = self._script(interview)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
