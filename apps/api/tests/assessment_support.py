"""Wire the assessment use cases into the test app with a scripted AI: SQLite, fakeredis, the real DuckDB.

Each AI step is a `Recording` of scripted models: they answer their replies in order, so a test states exactly
what the providers say; `Down` stands for a provider that never answers. No live provider is called.
"""

import json
from collections.abc import Callable
from datetime import datetime, timedelta

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.ports.ai import AiUnavailable, TextModel
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.application.use_cases.assessments import AssessmentUseCases
from src.application.use_cases.candidate_name import CandidateNames
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.candidate_name_store import SqlCandidateNameStore
from src.infrastructure.database.engine import create_session_factory
from src.main import build_certificate_issue
from tests.evaluation_fakes import ScriptedTextModel

ASSESSMENTS = "/api/v1/assessment"
GENERATE = "/api/v1/challenge/generate"
EXECUTE = "/api/v1/challenge/execute"
SUBMIT = "/api/v1/challenge/submit"
RESPOND = "/api/v1/interview/respond"
QUESTION = "/api/v1/interview/question"


class Down:
    """A provider that is down: every call is an availability failure."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, system: str, user: str) -> str:
        self.calls += 1
        raise AiUnavailable("down")


class Recording:
    """A `ModelsFor` that remembers each assessment id it was asked for (the ADR 0001 cap key)."""

    def __init__(self, *models: TextModel) -> None:
        self.models = list(models)
        self.assessment_ids: list[str | None] = []

    def __call__(self, assessment_id: str | None) -> list[TextModel]:
        self.assessment_ids.append(assessment_id)
        return self.models


def scripted(*replies: str | Exception) -> Recording:
    return Recording(ScriptedTextModel(*replies))


def question_reply(text: str, line: int, snippet: str) -> str:
    return json.dumps({"question": {"text": text, "line_start": line, "line_end": line, "snippet": snippet}})


def grading_reply(reasoning: int, independence: int, evidence: str) -> str:
    return json.dumps(
        {
            "reasoning": {"score": reasoning, "evidence": [evidence]},
            "independence": {"score": independence, "evidence": [evidence]},
        }
    )


def feedback_reply(evidence: str) -> str:
    point = {"text": "The count covers every row of the day.", "evidence": evidence}
    return json.dumps(
        {
            "strengths": [point],
            "mistakes": [{**point, "text": "The empty day was not considered."}],
            "improvements": [{**point, "text": "Think about the days with no orders."}],
            "recommendations": ["Aggregate functions over empty groups"],
        }
    )


def install_assessments(
    app: FastAPI,
    engine: AsyncEngine,
    clock: Callable[[], datetime],
    *,
    questions: Recording,
    grading: Recording,
    feedback: Recording,
) -> AssessmentUseCases:
    """The use cases on the app's database with the scripted AI, the certificate issue and the name routes."""
    sessions = create_session_factory(engine)
    assessments = AssessmentUseCases(
        SqlAssessmentRepository(sessions),
        wait=timedelta(days=30),
        other_tracks_wait=timedelta(days=7),
        challenge_minutes=60,
        evaluation=AssessmentEvaluation(questions=questions, grading=grading, feedback=feedback),
        clock=clock,
    )
    app.state.assessments = assessments
    app.state.certificate_issue = build_certificate_issue(engine)
    app.state.candidate_names = CandidateNames(SqlCandidateNameStore(sessions))
    return assessments
