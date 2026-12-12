"""Why an assessment request is refused (BR-001, BR-006, BR-014).

The presentation layer maps each to its error.

A refusal names only what the candidate can act on: their own assessment in progress, the date a track opens
again, or the step the assessment is at. Never a score, an answer or the answer key.
"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID


class StepConflict(StrEnum):
    """The assessment is not at the step the request needs."""

    ALREADY_SUBMITTED = "already_submitted"  # another solution was submitted already
    NOT_SUBMITTED = "not_submitted"
    NOT_THE_OPEN_TURN = "not_the_open_turn"  # the answer is for a question not waiting for one
    INTERVIEW_NOT_FINISHED = "interview_not_finished"
    REPORT_MISSING = "report_missing"
    FINISHED = "finished"  # passed, not passed or abandoned: nothing changes any more
    # Another request holds this assessment's step (running the solution or waiting on the AI): retry shortly,
    # and the retry reads what it stored.
    STEP_RUNNING = "step_running"


class AssessmentRefused(Exception):
    """Base of every assessment refusal; its message carries no candidate content."""


class AssessmentInProgress(AssessmentRefused):
    """BR-014: the account already has an assessment in progress, on any track."""

    def __init__(self, assessment_id: UUID) -> None:
        super().__init__("assessment in progress")
        self.assessment_id = assessment_id


class TrackWaitingPeriod(AssessmentRefused):
    """BR-014: this track did not pass recently; a new assessment on it opens at `opens_at`."""

    def __init__(self, opens_at: datetime) -> None:
        super().__init__("track waiting period")
        self.opens_at = opens_at


class TrackUnavailable(AssessmentRefused):
    """BR-003: the track's code needs the D-01 sandbox, which does not exist yet."""

    def __init__(self) -> None:
        super().__init__("track unavailable")


class InterviewOver(AssessmentRefused):
    """BR-006: the interview has ended; a further answer is refused."""

    def __init__(self) -> None:
        super().__init__("interview over")


class AssessmentStepConflict(AssessmentRefused):
    def __init__(self, conflict: StepConflict) -> None:
        super().__init__(f"step conflict: {conflict.value}")
        self.conflict = conflict


class AssessmentNotFound(AssessmentRefused):
    """Unknown, or another account's: the same answer for both (BR-014, BR-015)."""

    def __init__(self) -> None:
        super().__init__("assessment not found")
