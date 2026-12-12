"""The port for generating a challenge (ADR 0003); evaluating a submission is `AssessmentEvaluation`.

The routes reach the implementations only through these interfaces; `main.py` wires them.
"""

from typing import Protocol

from src.application.dto.challenge import GeneratedChallenge
from src.domain.value_objects.track import Track


class ChallengeGenerator(Protocol):
    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        """Generate the whole challenge of `track` in one AI call.

        `assessment_id` counts the AI calls toward that assessment's cap (ADR 0001); None counts none.
        Raises `AiUnavailable` when no provider gave a valid answer. Whether the track may start is decided
        before this call (BR-001).
        """
        ...
