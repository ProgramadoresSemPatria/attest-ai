"""Ports for generating a challenge and running SQL in isolation (ADR 0003).

Evaluation lives in `assessment_evaluation`.

The use cases reach the implementations only through these interfaces; `main.py` wires them.
"""

from collections.abc import Sequence
from typing import Protocol

from src.application.dto.challenge import Dataset, GeneratedChallenge, SqlRun
from src.domain.value_objects.track import Track


class ChallengeGenerator(Protocol):
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """Generate the whole challenge of `track` in one AI call.

        `assessment_id` counts the AI calls toward that assessment's cap (ADR 0001); None counts none.
        Raises `AppError(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)` for a track that does not generate a
        challenge, before any AI call, and `AiUnavailable` when no provider gave a valid answer.
        """
        ...


class ExecutorBusy(Exception):
    """Every execution slot of this API instance is taken: refuse with a retryable error, never queue."""


class SqlExecutor(Protocol):
    async def run(
        self, *, datasets: Sequence[Dataset], expected: str, candidate: str, time_limit_seconds: float
    ) -> SqlRun:
        """Run both queries on a fresh copy of each dataset, in a child process (BR-003, ADR 0002).

        Never raises for what the SQL does: a SQL error, a forbidden operation, a resource limit or the time
        limit comes back in the result. Raises `ExecutorBusy` when no slot is free.
        """
        ...
