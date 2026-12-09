import random

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class GeneratedChallengePayload(BaseModel):
    seed: int = Field(..., description="Unique seed integer for reproducibility")
    scenario: str = Field(..., description="Technical engineering scenario description")
    dataset: str = Field(..., description="Raw dataset or payload content formatted as text/json")


class GeminiChallengeService:
    def __init__(self):
        import os

        key = os.getenv("GEMINI_API_KEY", "")
        self.client = genai.Client(api_key=key if key else None)

    def generate_challenge(self, track: str) -> GeneratedChallengePayload:
        seed = random.randint(10000, 99999)  # noqa: S311
        prompt = (
            f"Generate a rigorous technical challenge for the track: '{track}'. "
            f"Use seed {seed}. "
            "Return a JSON object matching the requested schema with 'seed', 'scenario', and 'dataset'."
        )

        try:
            response = self.client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GeneratedChallengePayload,
                    temperature=0.7,
                ),
            )

            if response.parsed:
                return response.parsed

            import json

            data = json.loads(response.text)
            return GeneratedChallengePayload(
                seed=data.get("seed", seed),
                scenario=data.get("scenario", "Default scenario"),
                dataset=data.get("dataset", "Default dataset"),
            )
        except Exception:
            return GeneratedChallengePayload(
                seed=seed,
                scenario=f"Fallback technical scenario for {track} with seed {seed}.",
                dataset=f"id,value\n1,100\n2,200\n# Fallback dataset for {track}",
            )
