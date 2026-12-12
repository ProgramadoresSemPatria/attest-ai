"""Where assessments are stored (ADR 0003: a repository port in application).

Contract for implementers (the lifecycle relies on every point):

- Every read is scoped to the account in the query itself: another account's assessment and an unknown id
  both answer None, indistinguishably (BR-008, BR-014, BR-015).
- At most one assessment per account is in progress, enforced by the database, so two concurrent starts
  create one (BR-014): the loser gets `AssessmentInProgress` naming the winner.
- Every write is conditional and says whether it changed anything: a submission, an answer, the end of the
  interview, the report and the feedback are each written once and never replaced; a question is stored at
  its position once. A request that lost a race, or a retry, reads what the winner stored instead of writing
  again. Writes after an assessment has finished change nothing (BR-008: its status, track and scores never
  change once finished).
- The step lease is taken by one conditional write: of two requests for a free or expired lease, one gets it.
  It is released only by its holder's token, and expires on its own at `until`, so a holder that died
  blocks the step for at most the lease.
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.application.dto.assessment import AssessmentRecord, NewAssessment, StoredTurn, Submission
from src.application.services.feedback import CandidateFeedback
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track


class AssessmentStore(Protocol):
    async def create(self, assessment: NewAssessment) -> None:
        """Store a new assessment in progress; `AssessmentInProgress` when the account already has one."""
        ...

    async def in_progress(self, account_id: UUID) -> UUID | None: ...

    async def last_not_passed_end(self, account_id: UUID, track: Track) -> datetime | None:
        """When the account's latest assessment on `track` that did not pass (or was abandoned) ended."""
        ...

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentRecord | None: ...

    async def record_submission(self, assessment_id: UUID, submission: Submission) -> bool: ...

    async def acquire_step(self, assessment_id: UUID, lease: UUID, now: datetime, until: datetime) -> bool:
        """Take the assessment's step lease until `until`; False when another holds it or it is not in
        progress."""
        ...

    async def release_step(self, assessment_id: UUID, lease: UUID) -> None:
        """Give back the lease `lease`; nothing when it is no longer held by that token."""
        ...

    async def add_turn(self, assessment_id: UUID, turn: StoredTurn, at: datetime) -> bool:
        """Store a question at its position; False when a question is already stored there."""
        ...

    async def record_answer(self, assessment_id: UUID, position: int, answer: str, at: datetime) -> bool: ...

    async def end_interview(self, assessment_id: UUID, at: datetime) -> bool: ...

    async def record_report(self, assessment_id: UUID, scores: ReportScores, at: datetime) -> bool: ...

    async def record_feedback(
        self, assessment_id: UUID, feedback: CandidateFeedback, at: datetime
    ) -> bool: ...

    async def abandon(self, assessment_id: UUID, at: datetime) -> bool:
        """End an assessment in progress as abandoned (BR-014); False when it was not in progress."""
        ...
