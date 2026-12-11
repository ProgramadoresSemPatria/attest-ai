import random

from pydantic import BaseModel, Field

from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.ai import ModelsFor
from src.application.services.ai_output import validated_any
from src.domain.value_objects.track import Track


class GeneratedChallengePayload(BaseModel):
    """The model's answer; every field is required: a missing one is discarded, never filled in (BR-007)."""

    seed: int = Field(..., description="Unique seed integer for reproducibility")
    scenario: str = Field(..., min_length=1, description="Technical engineering scenario description")
    dataset: str = Field(
        ..., min_length=1, description="Raw dataset or payload content formatted as text/json"
    )


RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "seed": {"type": "INTEGER"},
        "scenario": {"type": "STRING"},
        "dataset": {"type": "STRING"},
    },
    "required": ["seed", "scenario", "dataset"],
}
TEMPERATURE = 0.7

SYSTEM = (
    "You write rigorous technical challenges. "
    "Return a JSON object matching the requested schema with 'seed', 'scenario', and 'dataset'. "
    "Return strictly JSON."
)


class GeminiChallengeService:
    def __init__(self, models_for: ModelsFor) -> None:
        """`models_for` gives the guarded providers in fallback order; Gemini's answers in `RESPONSE_SCHEMA`.

        The prompt and the output schema are the same for every provider (ADR 0001).
        """
        self._models_for = models_for

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        seed = random.randint(10000, 99999)  # noqa: S311
        prompt = f"Generate a rigorous technical challenge for the track: '{track.value}'. Use seed {seed}."
        checked = await validated_any(
            self._models_for(assessment_id), SYSTEM, prompt, GeneratedChallengePayload
        )
        return GeneratedChallenge(seed=checked.seed, scenario=checked.scenario, dataset=checked.dataset)
