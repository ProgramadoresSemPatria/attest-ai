"""Gemini response schemas for the evaluation steps (ADR 0001); Groq gets JSON mode.

They only steer the provider's output: the Pydantic schemas and semantic checks in the application layer
decide what is accepted (BR-007), so a provider that ignores these is still checked.
"""

from typing import Final

TEMPERATURE: Final = 0.3

_STRING: Final = {"type": "STRING"}
_STRINGS: Final = {"type": "ARRAY", "items": _STRING}
_JUDGEMENT: Final = {
    "type": "OBJECT",
    "properties": {"score": {"type": "INTEGER"}, "evidence": _STRINGS},
    "required": ["score", "evidence"],
}
_POINTS: Final = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {"text": _STRING, "evidence": _STRING},
        "required": ["text", "evidence"],
    },
}

QUESTION_RESPONSE_SCHEMA: Final = {
    "type": "OBJECT",
    "properties": {
        "question": {
            "type": "OBJECT",
            "nullable": True,
            "properties": {
                "text": _STRING,
                "line_start": {"type": "INTEGER"},
                "line_end": {"type": "INTEGER"},
                "snippet": _STRING,
            },
            "required": ["text", "line_start", "line_end", "snippet"],
        }
    },
    "required": ["question"],
}

GRADING_RESPONSE_SCHEMA: Final = {
    "type": "OBJECT",
    "properties": {"technical": _JUDGEMENT, "reasoning": _JUDGEMENT, "independence": _JUDGEMENT},
    "required": ["technical", "reasoning", "independence"],
}

FEEDBACK_RESPONSE_SCHEMA: Final = {
    "type": "OBJECT",
    "properties": {
        "strengths": _POINTS,
        "mistakes": _POINTS,
        "improvements": _POINTS,
        "recommendations": _STRINGS,
    },
    "required": ["strengths", "mistakes", "improvements", "recommendations"],
}
