"""What the certificate issue use case needs from assessments and accounts (BR-008, ADR 0003, ADR 0004).

Two read-only ports, implemented by whoever owns that data. Neither exists yet: assessments are not stored
and the account has no name, so until they do the issue route answers 503 and nothing is issued.

Contract for implementers (the issue use case relies on every point):

- `AssessmentReader.get_owned` answers only from server-side storage, scoped to the account in the query
  itself: another account's assessment and an unknown id both answer None, indistinguishably (BR-008).
- `status`, `interview_finished` and `final_scores` are the stored facts: the status is the report's pass
  decision against the D-03 minimum; the scores are the report's validated final scores (BR-007), whole
  numbers from 0 to 100. Nothing from a request or from unvalidated AI output.
- Once an assessment is finished, its status, track and final scores never change (BR-008): the certificate
  copies them once, at issue.
- `CandidateNameReader.get_name` answers the account's stored name as the candidate gave it, or None when
  there is none; it is copied into the certificate at issue and never updated there (ADR 0004).
"""

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from src.domain.policies.certificate_eligibility import FinalScores
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class AssessmentForCertificate:
    """The stored facts of one assessment that decide and fill its certificate. No score in the repr."""

    assessment_id: UUID
    account_id: UUID
    track: Track
    status: AssessmentStatus
    interview_finished: bool
    final_scores: FinalScores | None = field(repr=False)


class AssessmentReader(Protocol):
    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentForCertificate | None:
        """The assessment when it exists and belongs to the account; None otherwise, the same for both."""
        ...


class CandidateNameReader(Protocol):
    async def get_name(self, account_id: UUID) -> str | None:
        """The account's stored name, or None when the candidate has not given one."""
        ...
