"""A synchronous AI route answers before the BFF gives up: its AI work gets one 8 s operation."""

import asyncio
import re
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fakeredis import FakeServer
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.challenge import GeneratedChallenge
from src.application.services.ai_operation import DEFAULT_MAX_REQUESTS, AiOperation, current_ai_operation
from src.application.services.ai_output import validated_any
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.presentation.api import ai_deadline
from src.presentation.api.ai_deadline import BFF_REQUEST_TIMEOUT_SECONDS, SYNC_AI_ROUTE_SECONDS
from tests.assessment_support import install_lifecycle
from tests.conftest import Outbox
from tests.support import AUTH, create_verified_account, creds, error_code
from tests.test_challenge_generation import challenge

pytestmark = pytest.mark.anyio

GENERATE = "/api/v1/challenge/generate"
EMAIL = "candidate@example.com"
WEB_FASTAPI_CONFIG = Path(__file__).resolve().parents[2] / "web/src/server/utils/fastapi/config.ts"


async def login(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


class RecordingGenerator:
    def __init__(self) -> None:
        self.seen: list[tuple[AiOperation | None, float]] = []

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        operation = current_ai_operation()
        self.seen.append((operation, operation.remaining_seconds() if operation else 0.0))
        return challenge()


class Drip(httpx.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b" "


class Payload(BaseModel):
    statement: str


class StalledGemini:
    """The real Gemini client and validation, against a provider that never finishes its answer."""

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        model = GeminiTextModel(
            "g-key", "m", transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Drip()))
        )
        await validated_any([model], "s", "u", Payload)
        return challenge()


def test_the_route_budget_leaves_response_overhead_under_the_bff_limit() -> None:
    assert BFF_REQUEST_TIMEOUT_SECONDS - SYNC_AI_ROUTE_SECONDS >= 2.0


def test_the_mirrored_bff_limit_matches_the_web() -> None:
    match = re.search(r"REQUEST_TIMEOUT_MS\s*=\s*([\d_]+)", WEB_FASTAPI_CONFIG.read_text(encoding="utf-8"))
    assert match is not None
    assert int(match.group(1).replace("_", "")) / 1000 == BFF_REQUEST_TIMEOUT_SECONDS


async def test_the_ai_work_runs_in_one_route_operation_closed_after_the_answer(
    app: FastAPI, db_engine: AsyncEngine, redis_server: FakeServer, client: AsyncClient, outbox: Outbox
) -> None:
    generator = RecordingGenerator()
    install_lifecycle(app, db_engine, redis_server, generator=generator)
    await login(client, outbox)

    response = await client.post(GENERATE, json={"track": "data_engineer"})

    assert response.status_code == 201
    [(operation, remaining)] = generator.seen
    assert operation is not None
    assert SYNC_AI_ROUTE_SECONDS - 1 < remaining <= SYNC_AI_ROUTE_SECONDS
    assert operation.max_requests == DEFAULT_MAX_REQUESTS
    assert operation.closed


async def test_a_stalled_provider_ends_in_503_within_the_route_budget(
    app: FastAPI,
    db_engine: AsyncEngine,
    redis_server: FakeServer,
    client: AsyncClient,
    outbox: Outbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The same mechanism at 0.5 s instead of 8, so the test does not wait 8 s.
    monkeypatch.setattr(ai_deadline, "SYNC_AI_ROUTE_SECONDS", 0.5)
    install_lifecycle(app, db_engine, redis_server, generator=StalledGemini())
    await login(client, outbox)

    started = time.monotonic()
    response = await client.post(GENERATE, json={"track": "data_engineer"})

    assert response.status_code == 503
    assert error_code(response) == "SERVICE_UNAVAILABLE"
    assert time.monotonic() - started < 2.0
