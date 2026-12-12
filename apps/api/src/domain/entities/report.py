from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class PartResult:
    """How many of a part's hidden tests passed on the server (BR-004)."""

    hidden_passed: int
    hidden_total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Report:
    """The BR-007 scores, whole numbers from 0 to 100, and whether the assessment passed."""

    technical: int
    reasoning: int
    independence: int
    final: int
    passed: bool
