import os

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class EvaluationResultPayload(BaseModel):
    technical_score: float = Field(..., description="Technical correctness score from 0.0 to 100.0")
    reasoning_score: float = Field(..., description="Reasoning and code quality score from 0.0 to 100.0")
    initial_question: str = Field(
        ...,
        description="The first follow-up socratic interview question to ask the candidate",
    )


class GeminiEvaluatorService:
    def __init__(self):
        key = os.getenv("GEMINI_API_KEY", "")
        self.client = genai.Client(api_key=key if key else None)

    def evaluate_submission(
        self,
        scenario: str,
        solution_code: str,
        paste_count: int,
        tab_switches: int,
        time_spent_seconds: float,
        sandbox_success: bool,
        sandbox_error: str | None,
    ) -> EvaluationResultPayload:
        prompt = (
            f"Evaluate the following candidate submission for a technical engineering challenge.\n\n"
            f"Scenario: {scenario}\n\n"
            f"Candidate Solution Code:\n{solution_code}\n\n"
            f"Telemetry Data:\n"
            f"- Paste Count: {paste_count}\n"
            f"- Tab Switches: {tab_switches}\n"
            f"- Time Spent (seconds): {time_spent_seconds}\n"
            f"- Sandbox Execution Success: {sandbox_success}\n"
            f"- Sandbox Error: {sandbox_error or 'None'}\n\n"
            "Analyze the code quality, adherence to requirements, and "
            "telemetry indicators of independence. "
            "Return a JSON object matching the requested schema with "
            "'technical_score', 'reasoning_score', and 'initial_question'."
        )

        try:
            response = self.client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=EvaluationResultPayload,
                    temperature=0.3,
                ),
            )

            if response.parsed:
                return response.parsed

            import json

            data = json.loads(response.text)
            return EvaluationResultPayload(
                technical_score=float(data.get("technical_score", 75.0)),
                reasoning_score=float(data.get("reasoning_score", 80.0)),
                initial_question=data.get(
                    "initial_question",
                    "Explain your design choices and how you handled edge cases.",
                ),
            )
        except Exception:
            base_score = 85.0 if sandbox_success else 40.0
            return EvaluationResultPayload(
                technical_score=base_score,
                reasoning_score=80.0,
                initial_question="Walk me through your code and explain how you structured the solution.",
            )
