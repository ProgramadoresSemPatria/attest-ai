"""Ports for generating a challenge, running a submission and evaluating it (ADR 0003).

The routes reach the implementations only through these interfaces; `main.py` wires them.
"""

from typing import Protocol

from src.application.dto.challenge import GeneratedChallenge, SqlExecution, SubmissionEvaluation
from src.domain.value_objects.track import Track


class ChallengeGenerator(Protocol):
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """Generate the whole challenge of `track` in one AI call.

        `assessment_id` counts the AI calls toward that assessment's cap (ADR 0001); None counts none.
        Raises `AppError(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)` for a track that does not generate a
        challenge, before any AI call, and `AiUnavailable` when no provider gave a valid answer.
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


class SqlRunner(Protocol):
    def execute_sql_challenge(self, dataset_payload: str, solution_code: str) -> SqlExecution: ...
