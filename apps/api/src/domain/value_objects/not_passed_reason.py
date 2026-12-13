from enum import StrEnum


class NotPassedReason(StrEnum):
    """Why an assessment ended as not passed. The web's schema mirrors these values: they never change."""

    TIME_OVER = "time_over"  # the challenge time ended without a submission (BR-017)
    NOTHING_ANSWERED = "nothing_answered"  # every part blank or still its starter code (BR-006)
    FEW_SOLVED_PARTS = "few_solved_parts"  # below the track's minimum (BR-007)
    LOW_REASONING = "low_reasoning"
    LOW_FINAL_SCORE = "low_final_score"
