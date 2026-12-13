from dataclasses import dataclass

from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.policies.certificate_record import SCORE_MAX, SCORE_MIN


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportScores:
    """The three authoritative scores of a report (BR-007), each an integer from 0 to 100.

    The bounds are the certificate record's (ADR 0004), so a report is always issuable as far as scores go.
    Nothing here weighs the scores, combines them or decides whether the assessment passed: that is D-03.
    """

    technical_score: int
    reasoning_score: int
    independence_score: int

    def __post_init__(self) -> None:
        for name in ("technical_score", "reasoning_score", "independence_score"):
            value = getattr(self, name)
            # `type(...) is int` refuses `bool`, which `isinstance` would accept.
            if type(value) is not int:
                raise EvaluationRejected(name, EvaluationRule.TYPE)
            if not SCORE_MIN <= value <= SCORE_MAX:
                raise EvaluationRejected(name, EvaluationRule.RANGE)
