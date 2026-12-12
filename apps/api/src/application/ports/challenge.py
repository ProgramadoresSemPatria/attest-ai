"""Ports for generating a challenge and evaluating a submission (ADR 0003).

The routes reach the implementations only through these interfaces; `main.py` wires them.
"""

from typing import Protocol

from src.application.dto.challenge import GeneratedChallenge, SubmissionEvaluation
from src.domain.value_objects.track import Track


class ChallengeGenerator(Protocol):
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """The whole challenge of `track`.

        `assessment_id` counts the AI calls toward that assessment's cap (ADR 0001); None counts none.
        Raises `AiUnavailable` when no provider gave a valid answer; with the Blueprint fallback,
        `AppError` SERVICE_UNAVAILABLE when no Blueprint could stand in either (BR-002). Whether the track may
        start is decided before this call (BR-001).
        """
        ...


class SubmissionEvaluator(Protocol):
    async def evaluate_submission(
        self,
        scenario: str,
        solution_code: str,
        paste_count: int,
        tab_switches: int,
        time_spent_seconds: float,
        sandbox_success: bool,
        sandbox_error: str | None,
        assessment_id: str | None = None,
    ) -> SubmissionEvaluation: ...
