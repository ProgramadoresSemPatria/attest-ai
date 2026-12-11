import random

from pydantic import BaseModel, Field

from src.application.dto.challenge import GeneratedChallenge
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_client import GeminiClient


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


class GeminiChallengeService:
    def __init__(self, client: GeminiClient) -> None:
        self._client = client

    async def generate_challenge(self, track: Track) -> GeneratedChallenge:
        seed = random.randint(10000, 99999)  # noqa: S311
        prompt = (
            f"Generate a rigorous technical challenge for the track: '{track.value}'. "
            f"Use seed {seed}. "
            "Return a JSON object matching the requested schema with 'seed', 'scenario', and 'dataset'."
        )
        checked = await self._client.generate(
            f"<instructions>{prompt}</instructions>\nReturn strictly JSON.",
            RESPONSE_SCHEMA,
            temperature=0.7,
            output=GeneratedChallengePayload,
        )
        return GeneratedChallenge(seed=checked.seed, scenario=checked.scenario, dataset=checked.dataset)
