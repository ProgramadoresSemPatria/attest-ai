"""Why an assessment step is refused (BR-006, BR-007, BR-015), beside the shared `AppError` codes.

A step conflict names only what the candidate can act on: the step the assessment is at. It travels as
`ASSESSMENT_STEP_CONFLICT` with this reason. Never a score, an answer or the answer key.
"""

from enum import StrEnum

from src.domain.exceptions.errors import AppError, ErrorCode


class StepConflict(StrEnum):
    """The assessment is not at the step the request needs."""

    ALREADY_SUBMITTED = "already_submitted"  # another solution was submitted already
    NOT_SUBMITTED = "not_submitted"
    NOT_THE_OPEN_TURN = "not_the_open_turn"  # the answer is for a question not waiting for one
    INTERVIEW_NOT_FINISHED = "interview_not_finished"
    REPORT_MISSING = "report_missing"  # ended with no grade: time over, or no part answered
    FINISHED = "finished"  # the step can no longer happen: abandoned, or ended another way
    # Another request holds this assessment's step (running the tests or waiting on the AI): retry shortly,
    # and the retry reads what it stored.
    STEP_RUNNING = "step_running"


def step_conflict(conflict: StepConflict) -> AppError:
    return AppError(ErrorCode.ASSESSMENT_STEP_CONFLICT, {"reason": conflict.value})
