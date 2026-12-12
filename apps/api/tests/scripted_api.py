"""The real app with scripted AI providers, for opt-in tests that cross processes (`tests.live_stack`).

Served as `tests.scripted_api:app` under uvicorn. Everything is the production wiring of `src.main` (auth,
PostgreSQL, Redis, certificate issue, the child-process SQL executor) except the AI: no provider is called.
Each AI service answers, in order, the replies in `ATTEST_SCRIPTED_AI` (JSON, one list per service:
`challenge`, `questions`, `grading`, `feedback`). A reply is `{"reply": text}`, optionally with
`"delay": seconds` before it answers, or `{"down": true}` for a provider that fails. The platform's retry
waits are zero, so a provider that is down three times answers 503 at once. Never used by the app itself.
"""

import asyncio
import os
from datetime import timedelta

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from src.application.ports.ai import AiUnavailable, TextModel
from src.application.services import ai_output
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.application.use_cases.assessment_lifecycle import AssessmentLifecycle
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.infrastructure.database.assessment_repository import SqlAssessmentStore
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.execution.sql_executor import SubprocessSqlExecutor
from src.main import create_app


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str | None = None
    delay: float = 0.0
    down: bool = False


class _Script(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge: list[_Reply] = []
    questions: list[_Reply] = []
    grading: list[_Reply] = []
    feedback: list[_Reply] = []


class _Scripted:
    """One service's provider: its replies in order; a reply past the end fails like a provider down."""

    def __init__(self, replies: list[_Reply]) -> None:
        self._replies = list(replies)

    async def complete(self, system: str, user: str) -> str:
        if not self._replies:
            raise AiUnavailable("script exhausted")
        reply = self._replies.pop(0)
        if reply.delay:
            await asyncio.sleep(reply.delay)
        if reply.down or reply.reply is None:
            raise AiUnavailable("scripted provider down")
        return reply.reply

    def models(self, _assessment_id: str | None) -> list[TextModel]:
        return [self]


def build() -> FastAPI:
    ai_output.RETRY_DELAYS = (0.0, 0.0)
    script = _Script.model_validate_json(os.environ["ATTEST_SCRIPTED_AI"])
    app = create_app()
    settings = app.state.settings
    engine = create_engine(settings.database_url)
    challenge = _Scripted(script.challenge)
    app.state.assessment_lifecycle = AssessmentLifecycle(
        store=SqlAssessmentStore(create_session_factory(engine)),
        generator=GeminiChallengeService(
            {Track.DATA_ENGINEER: challenge.models, Track.FULL_STACK_ENGINEER: challenge.models}
        ),
        executor=SubprocessSqlExecutor(max_concurrent=2),
        evaluation=AssessmentEvaluation(
            questions=_Scripted(script.questions).models,
            grading=_Scripted(script.grading).models,
            feedback=_Scripted(script.feedback).models,
        ),
        executions=app.state.attempts,
        retry_wait=timedelta(0),
    )
    return app


def script_json(**services: list[dict[str, object]]) -> str:
    """The `ATTEST_SCRIPTED_AI` value for these replies, checked against the schema above."""
    return _Script.model_validate(services).model_dump_json()


app = build() if "ATTEST_SCRIPTED_AI" in os.environ else None
