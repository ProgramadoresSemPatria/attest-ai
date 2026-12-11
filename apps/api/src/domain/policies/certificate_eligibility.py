"""Whether an assessment may be certified (BR-008): its interview ended, its report exists and it passed.

Pure: it reads the facts the assessment already stores and decides nothing else. The pass itself is the
report's decision against the D-03 minimum score, stored as the assessment's status; this policy never
recomputes it from the scores, and never treats a missing fact as satisfied.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from src.domain.value_objects.assessment_status import AssessmentStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class FinalScores:
    """The report's three final scores, 0 to 100 (BR-007), as stored. No field shows in the repr."""

    technical: int = field(repr=False)
    reasoning: int = field(repr=False)
    independence: int = field(repr=False)


class NotEligibleReason(StrEnum):
    """Why an assessment cannot be certified, in the order the policy checks."""

    NOT_FINISHED = "not_finished"
    NOT_PASSED = "not_passed"
    INTERVIEW_NOT_FINISHED = "interview_not_finished"
    REPORT_MISSING = "report_missing"


@dataclass(frozen=True, slots=True)
class Eligible:
    scores: FinalScores


@dataclass(frozen=True, slots=True)
class NotEligible:
    reason: NotEligibleReason


type Eligibility = Eligible | NotEligible


def certificate_eligibility(
    status: AssessmentStatus, *, interview_finished: bool, final_scores: FinalScores | None
) -> Eligibility:
    """BR-008: eligible only when finished as passed, with the interview ended and the report's scores stored.

    Each fact is required on its own: a passed status without a finished interview or without a report is
    refused too, so an inconsistent assessment fails closed.
    """
    if status is AssessmentStatus.IN_PROGRESS:
        return NotEligible(NotEligibleReason.NOT_FINISHED)
    if status is not AssessmentStatus.PASSED:
        return NotEligible(NotEligibleReason.NOT_PASSED)
    if interview_finished is not True:
        return NotEligible(NotEligibleReason.INTERVIEW_NOT_FINISHED)
    if final_scores is None:
        return NotEligible(NotEligibleReason.REPORT_MISSING)
    return Eligible(final_scores)
