"""Wire a real assessment lifecycle into the test app: SQLite store, fakeredis counts, the real executor.

The AI is scripted (`ScriptedTextModel`): each model answers its replies in order, so a test states exactly
what the providers say. No live provider is called.
"""

from datetime import timedelta

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.ports.ai import ModelsFor, TextModel
from src.application.ports.challenge import ChallengeGenerator, SqlExecutor
from src.application.services import ai_output
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.application.use_cases.assessment_lifecycle import AssessmentLifecycle
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.infrastructure.database.assessment_repository import SqlAssessmentStore
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.execution.sql_executor import SubprocessSqlExecutor
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from tests.conftest import Outbox
from tests.evaluation_fakes import ScriptedTextModel
from tests.support import AUTH, create_verified_account, creds

ASSESSMENTS = "/api/v1/assessment"
GENERATE = "/api/v1/challenge/generate"
SUBMIT = "/api/v1/challenge/submit"
RESPOND = "/api/v1/interview/respond"
QUESTION = "/api/v1/interview/question"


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


def install_lifecycle(
    app: FastAPI,
    engine: AsyncEngine,
    redis_server: FakeServer,
    *,
    challenge: ModelsFor | None = None,
    questions: ModelsFor | None = None,
    grading: ModelsFor | None = None,
    feedback: ModelsFor | None = None,
    generator: ChallengeGenerator | None = None,
    executor: SqlExecutor | None = None,
    retry_wait: timedelta = timedelta(0),
) -> AssessmentLifecycle:
    nothing = scripted()
    lifecycle = AssessmentLifecycle(
        store=SqlAssessmentStore(create_session_factory(engine)),
        generator=generator
        or GeminiChallengeService(
            {Track.DATA_ENGINEER: challenge or nothing, Track.FULL_STACK_ENGINEER: challenge or nothing}
        ),
        executor=executor or SubprocessSqlExecutor(max_concurrent=4),
        evaluation=AssessmentEvaluation(
            questions=questions or nothing, grading=grading or nothing, feedback=feedback or nothing
        ),
        executions=RedisAttemptCounter(FakeAsyncRedis(server=redis_server, decode_responses=True)),
        retry_wait=retry_wait,
    )
    app.state.assessment_lifecycle = lifecycle
    return lifecycle


def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """The platform's retry waits (1 s, 2 s) at zero, so a provider that fails costs no wall-clock time."""
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


async def login(client: AsyncClient, outbox: Outbox, email: str = "candidate@example.com") -> None:
    await create_verified_account(client, outbox, email)
    assert (await client.post(f"{AUTH}/login", json=creds(email))).status_code == 200
