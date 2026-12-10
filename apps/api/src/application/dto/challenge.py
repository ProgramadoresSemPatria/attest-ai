"""What the challenge ports answer, free of any provider's schema (ADR 0003)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GeneratedChallenge:
    seed: int
    scenario: str
    dataset: str


@dataclass(frozen=True, slots=True)
class SubmissionEvaluation:
    technical_score: float
    reasoning_score: float
    initial_question: str
