"""The AI work of a route fits in the BFF's wait, and the slow routes get a longer wait of their own.

The grade and the feedback wait long enough for a stalled first provider to be given up on and the other one
to answer (ADR 0001, BR-018). An interview step runs its AI inside one route operation of
`SYNC_AI_ROUTE_SECONDS`; when the provider stalls, the candidate gets a prepared question within the budget
instead of a timeout (BR-006). Generation and the submission's tests run outside these operations. The BFF
waits longer for these, for one run of a part and for no other route.
"""

import asyncio
import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.challenge import GeneratedChallenge
from src.application.services import ai_output
from src.application.services.ai_operation import AiOperation, current_ai_operation
from src.application.services.ai_output import RETRY_DELAYS
from src.application.use_cases.assessments import STEP_LEASE
from src.domain.policies.challenge_time import GENERATION_LIMIT
from src.domain.value_objects.track import Track
from src.infrastructure.ai import gemini_client
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.presentation.api import ai_deadline
from src.presentation.api.ai_deadline import (
    BFF_EXECUTE_TIMEOUT_SECONDS,
    BFF_GENERATE_TIMEOUT_SECONDS,
    BFF_GRADING_TIMEOUT_SECONDS,
    BFF_REQUEST_TIMEOUT_SECONDS,
    BFF_SUBMIT_TIMEOUT_SECONDS,
    GRADING_AI_SECONDS,
    SYNC_AI_ROUTE_SECONDS,
)
from tests.assessment_support import (
    ASSESSMENTS,
    GENERATE,
    RESPOND,
    SUBMIT,
    Recording,
    feedback_reply,
    grading_reply,
    install_assessments,
)
from tests.conftest import Outbox
from tests.evaluation_fakes import ScriptedTextModel
from tests.support import AUTH, create_verified_account, creds
from tests.test_challenge_generation import PART

pytestmark = pytest.mark.anyio

EMAIL = "candidate@example.com"
WEB_FASTAPI_CONFIG = Path(__file__).resolve().parents[2] / "web/src/server/utils/fastapi/config.ts"


async def login(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


class Drip(httpx.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b" "


def stalled_gemini() -> GeminiTextModel:
    """The real Gemini client against a provider that never finishes its answer."""
    return GeminiTextModel(
        "g-key", "m", transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Drip()))
    )


class RecordingGenerator:
    def __init__(self) -> None:
        self.seen: list[AiOperation | None] = []

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        self.seen.append(current_ai_operation())
        return GeneratedChallenge(track=track, seed=1, scenario="Orders per day", parts=(PART, PART))


def web_timeouts() -> dict[str, int]:
    source = WEB_FASTAPI_CONFIG.read_text(encoding="utf-8")
    found = {"default": re.search(r"REQUEST_TIMEOUT_MS\s*=\s*([\d_]+)", source)}
    for route in (
        "/challenge/generate",
        "/challenge/execute",
        "/challenge/submit",
        "/assessment/{id}/report",
        "/assessment/{id}/feedback",
    ):
        found[route] = re.search(rf'"POST {re.escape(route)}":\s*([\d_]+)', source)
    values: dict[str, int] = {}
    for name, match in found.items():
        assert match, f"{name} timeout not found in the web's FastAPI config"
        values[name] = int(match.group(1).replace("_", ""))
    return values


def test_the_route_budget_leaves_response_overhead_under_the_bff_limit() -> None:
    assert BFF_REQUEST_TIMEOUT_SECONDS - SYNC_AI_ROUTE_SECONDS >= 2.0


def test_the_mirrored_bff_limits_match_the_web() -> None:
    assert web_timeouts() == {
        "default": BFF_REQUEST_TIMEOUT_SECONDS * 1000,
        "/challenge/generate": BFF_GENERATE_TIMEOUT_SECONDS * 1000,
        "/challenge/execute": BFF_EXECUTE_TIMEOUT_SECONDS * 1000,
        "/challenge/submit": BFF_SUBMIT_TIMEOUT_SECONDS * 1000,
        "/assessment/{id}/report": BFF_GRADING_TIMEOUT_SECONDS * 1000,
        "/assessment/{id}/feedback": BFF_GRADING_TIMEOUT_SECONDS * 1000,
    }


def test_the_grading_budget_outlasts_a_stalled_provider_and_ends_before_the_lease_and_the_bff() -> None:
    stalled = gemini_client.TIMEOUT_SECONDS * (1 + len(RETRY_DELAYS)) + sum(RETRY_DELAYS)
    assert GRADING_AI_SECONDS - stalled >= 10  # what the other provider gets
    assert BFF_GRADING_TIMEOUT_SECONDS - GRADING_AI_SECONDS >= 5
    assert STEP_LEASE.total_seconds() > BFF_GRADING_TIMEOUT_SECONDS


def test_generation_fits_in_its_wait_and_ends_before_it_counts_as_stuck() -> None:
    # 20 s of AI by default (`AI_CHALLENGE_SECONDS`), then the answer-key check of its challenge and, when
    # that one fails, of the Blueprints'.
    assert 100 < BFF_GENERATE_TIMEOUT_SECONDS < GENERATION_LIMIT.total_seconds()
    # The submission's first question has its own 8 s; the tests get the rest.
    assert BFF_SUBMIT_TIMEOUT_SECONDS - SYNC_AI_ROUTE_SECONDS >= 30


async def test_generation_runs_outside_the_route_operation(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, outbox: Outbox
) -> None:
    generator = RecordingGenerator()
    app.state.challenge_generator = generator
    install_assessments(
        app,
        db_engine,
        lambda: datetime.now(UTC),
        questions=Recording(),
        grading=Recording(),
        feedback=Recording(),
    )
    await login(client, outbox)

    response = await client.post(GENERATE, json={"track": "data_engineer"})

    assert response.status_code == 201
    assert generator.seen == [None]


async def test_a_stalled_provider_gives_a_prepared_question_within_the_route_budget(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The same mechanism at 0.5 s instead of 8, so the test does not wait 8 s.
    monkeypatch.setattr(ai_deadline, "SYNC_AI_ROUTE_SECONDS", 0.5)
    app.state.challenge_generator = RecordingGenerator()
    install_assessments(
        app,
        db_engine,
        lambda: datetime.now(UTC),
        questions=Recording(stalled_gemini()),
        grading=Recording(),
        feedback=Recording(),
    )
    await login(client, outbox)
    started = (await client.post(GENERATE, json={"track": "data_engineer"})).json()["id"]

    before = time.monotonic()
    response = await client.post(
        SUBMIT, json={"assessment_id": started, "parts": [PART.expected_solution, ""]}
    )

    assert response.status_code == 200, response.text
    assert response.json()["question"]["source"] == "prepared"
    assert time.monotonic() - before < 3.0


async def test_br018_a_stalled_gemini_leaves_time_for_groq_to_grade_and_write_the_feedback(
    app: FastAPI, db_engine: AsyncEngine, client: AsyncClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real proportion, scaled down: one Gemini attempt (15 s) outlasts the 8 s of an interview step.
    monkeypatch.setattr(ai_deadline, "SYNC_AI_ROUTE_SECONDS", 0.1)
    monkeypatch.setattr(gemini_client, "TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))
    app.state.challenge_generator = RecordingGenerator()
    groq_grades = ScriptedTextModel(grading_reply(80, 80, "count(*)"))
    groq_writes = ScriptedTextModel(feedback_reply("count(*)"))
    install_assessments(
        app,
        db_engine,
        lambda: datetime.now(UTC),
        questions=Recording(),
        grading=Recording(stalled_gemini(), groq_grades),
        feedback=Recording(stalled_gemini(), groq_writes),
    )
    await login(client, outbox)
    started = (await client.post(GENERATE, json={"track": "data_engineer"})).json()["id"]
    await client.post(SUBMIT, json={"assessment_id": started, "parts": [PART.expected_solution, ""]})
    for turn in (1, 2):
        body = {"assessment_id": started, "turn": turn, "answer": "Each row is one order."}
        assert (await client.post(RESPOND, json=body)).status_code == 200

    graded = await client.post(f"{ASSESSMENTS}/{started}/report")
    written = await client.post(f"{ASSESSMENTS}/{started}/feedback")

    assert graded.status_code == 200, graded.text
    assert written.status_code == 200, written.text
    assert len(groq_grades.calls) == len(groq_writes.calls) == 1
