from enum import StrEnum


class InterviewRule(StrEnum):
    """Why an interview step was refused (BR-006). The presentation layer maps each to an API error code."""

    ENDED = "ended"
    NO_OPEN_QUESTION = "no_open_question"
    QUESTION_OPEN = "question_open"
    STALE_TURN = "stale_turn"
    ALREADY_ANSWERED = "already_answered"
    ANSWER_EMPTY = "answer_empty"
    ANSWER_TOO_LONG = "answer_too_long"
    OVER_CAP = "over_cap"
    DEEPER_NOT_ALLOWED = "deeper_not_allowed"
    PART_NOT_ALLOWED = "part_not_allowed"
    CITATION_MISSING = "citation_missing"
    MISSES_PASTE = "misses_paste"
    ALREADY_STAGED = "already_staged"
    NOTHING_STAGED = "nothing_staged"
    TOO_EARLY_TO_END = "too_early_to_end"


class InterviewRefused(Exception):
    """An interview step that breaks BR-006. The message names the rule only, never the candidate's text."""

    def __init__(self, rule: InterviewRule) -> None:
        super().__init__(f"interview step breaks rule {rule.value!r}")
        self.rule = rule
