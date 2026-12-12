from enum import StrEnum


class AssessmentStatus(StrEnum):
    """Where an assessment stands (BR-014): in progress, or finished as passed, not passed or abandoned.

    An assessment left pending by an AI failure (BR-006) is still in progress. Whether it passed is decided
    when its report is produced, against the minimum score of D-03; nothing here computes it.
    """

    IN_PROGRESS = "in_progress"
    PASSED = "passed"
    NOT_PASSED = "not_passed"
    ABANDONED = "abandoned"
