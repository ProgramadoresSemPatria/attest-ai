"""Storage of assessments, their challenge and each later step (BR-002, BR-004, BR-006, BR-007, BR-014,
BR-015, BR-017, BR-018).

Every read or change a candidate asks for names the account in the query itself, so another account's
assessment and an unknown id look the same; the step writes take an id the use case has already read as the
account's. Status changes are conditional on the current status: a late or repeated call changes nothing and
says so. Each step's columns are written once and never replaced:

  in_progress -> submitted (the submission) -> interviewing (the first question) -> pending (the last
  answer) -> passed | not_passed (the grade, with the end date)

A submission with no part answered goes straight from in_progress to not_passed. The step lease is taken by
one conditional write, released only by its holder's token, and expires on its own.
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.application.dto.assessment import AssessmentSummary, StoredAssessment, StoredTurn, Submission
from src.application.dto.challenge import GeneratedChallenge
from src.application.services.feedback import CandidateFeedback
from src.domain.entities.report import Report
from src.domain.policies.assessment_start import PastAssessment
from src.domain.value_objects.track import Track


class AssessmentRepository(Protocol):
    async def history(self, account_id: UUID) -> list[PastAssessment]:
        """Every assessment of the account, without its challenge."""
        ...

    async def summaries(self, account_id: UUID) -> list[AssessmentSummary]:
        """Every assessment of the account that has a challenge, newest first."""
        ...

    async def reserve(
        self, assessment_id: UUID, account_id: UUID, track: Track, started_at: datetime
    ) -> bool:
        """Store an assessment still generating; False when the account has another one in progress.

        The database decides, so two starts at the same moment create one.
        """
        ...

    async def show_challenge(
        self, assessment_id: UUID, challenge: GeneratedChallenge, deadline: datetime
    ) -> bool:
        """Store the challenge and put the assessment in progress; False when it is no longer generating."""
        ...

    async def discard(self, assessment_id: UUID) -> None:
        """Delete an assessment still generating, as if it never started; any other is left alone."""
        ...

    async def close_stale(
        self, account_id: UUID, *, generating_before: datetime, overdue_before: datetime
    ) -> None:
        """Discard the account's generation started before the first moment and end, as not passed, its
        challenge whose deadline is before the second one."""
        ...

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> StoredAssessment | None: ...

    async def abandon(self, assessment_id: UUID, account_id: UUID, at: datetime) -> bool:
        """End the account's assessment; False when it does not exist or has already ended."""
        ...

    async def record_submission(
        self, assessment_id: UUID, submission: Submission, *, ended_at: datetime | None
    ) -> bool:
        """Store the submission of an assessment in progress: `submitted`, or `not_passed` ending at
        `ended_at` when no part was answered. False when it is no longer in progress."""
        ...

    async def acquire_step(self, assessment_id: UUID, lease: UUID, now: datetime, until: datetime) -> bool:
        """Take the step lease until `until`; False while another holder's lease has not expired."""
        ...

    async def release_step(self, assessment_id: UUID, lease: UUID) -> None:
        """Give back the lease `lease`; nothing when it is no longer held by that token."""
        ...

    async def add_turn(self, assessment_id: UUID, turn: StoredTurn, at: datetime) -> bool:
        """Store a question at its position and put the assessment in `interviewing`; False when a question
        is already stored there or the interview is not open."""
        ...

    async def record_answer(self, assessment_id: UUID, position: int, answer: str, at: datetime) -> bool:
        """Store the answer of an open question once; False when it has one or the interview is not open."""
        ...

    async def end_interview(self, assessment_id: UUID, at: datetime) -> bool:
        """`interviewing` -> `pending`: the interview ended and the grade is due (BR-018)."""
        ...

    async def record_grade(self, assessment_id: UUID, report: Report, at: datetime) -> bool:
        """`pending` -> `passed` or `not_passed`, with the scores and the end date, in one write."""
        ...

    async def record_feedback(self, assessment_id: UUID, feedback: CandidateFeedback, at: datetime) -> bool:
        """Store the feedback of a graded assessment once (BR-015)."""
        ...
