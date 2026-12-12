from enum import StrEnum


class AssessmentStatus(StrEnum):
    """Where an assessment is. The web's schema mirrors these values: they never change."""

    GENERATING = "generating"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    INTERVIEWING = "interviewing"
    PENDING = "pending"
    PASSED = "passed"
    NOT_PASSED = "not_passed"
    ABANDONED = "abandoned"

    @property
    def is_finished(self) -> bool:
        return self in _FINISHED


_FINISHED = frozenset({AssessmentStatus.PASSED, AssessmentStatus.NOT_PASSED, AssessmentStatus.ABANDONED})
