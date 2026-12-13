from enum import StrEnum


class EvaluationRule(StrEnum):
    """Why a grading, report or feedback was refused. Diagnostics name the part and rule, never the value."""

    TYPE = "type"
    RANGE = "range"
    INCOMPLETE_INTERVIEW = "incomplete_interview"
    UNGROUNDED_EVIDENCE = "ungrounded_evidence"
    CODE_BLOCK = "code_block"
    REWRITTEN_CODE = "rewritten_code"
    ANSWER_KEY_LEAK = "answer_key_leak"
    MISSING_QUESTION = "missing_question"
    MISSING_ENTRY = "missing_entry"
    PASTED_SNIPPET_NOT_COVERED = "pasted_snippet_not_covered"
    INTERVIEW_OVER = "interview_over"
    REPEATED_QUESTION = "repeated_question"

    @property
    def regenerable(self) -> bool:
        """True when the model's output broke the rule, so the same request may be made again (BR-007).

        False when the caller broke it (an interview not finished or already over, a report score that a
        validated proposal cannot produce): no model call fixes that, and none should be made or retried.
        """
        return self not in _CALLER_RULES


class EvaluationRejected(Exception):
    """An evaluation that breaks BR-007 or BR-015. Internal: never shown to a client as is.

    The message carries the part and the rule only: the value may be a score, candidate text or answer key.
    """

    def __init__(self, part: str, rule: EvaluationRule) -> None:
        super().__init__(f"evaluation part {part!r} breaks rule {rule.value!r}")
        self.part = part
        self.rule = rule


_CALLER_RULES = frozenset(
    {
        EvaluationRule.TYPE,
        EvaluationRule.RANGE,
        EvaluationRule.INCOMPLETE_INTERVIEW,
        EvaluationRule.INTERVIEW_OVER,
    }
)
