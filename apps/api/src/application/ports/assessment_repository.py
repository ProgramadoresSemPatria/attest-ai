"""Storage of assessments and their challenge (BR-002, BR-014, BR-017).

Every read or change a candidate asks for names the account in the query itself, so another account's
assessment and an unknown id look the same. Status changes are conditional on the current status: a late or
repeated call changes nothing and says so.
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.application.dto.assessment import StoredAssessment
from src.application.dto.challenge import GeneratedChallenge
from src.domain.policies.assessment_start import PastAssessment
from src.domain.value_objects.track import Track


class AssessmentRepository(Protocol):
    async def history(self, account_id: UUID) -> list[PastAssessment]:
        """Every assessment of the account, without its challenge."""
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
