"""Ports for generating a challenge and running a submission (ADR 0003). Evaluation: `assessment_evaluation`.

The routes reach the implementations only through these interfaces; `main.py` wires them.
"""

from typing import Protocol

from src.application.dto.challenge import GeneratedChallenge, SqlExecution
from src.domain.value_objects.track import Track


class ChallengeGenerator(Protocol):
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """`assessment_id` counts the AI calls toward that assessment's cap (ADR 0001); None counts none."""
        ...


class SqlRunner(Protocol):
    def execute_sql_challenge(self, dataset_payload: str, solution_code: str) -> SqlExecution: ...
