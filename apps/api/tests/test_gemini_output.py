"""Gemini output is used only after schema validation (BR-007); retries and model id follow ADR 0001."""

import json

import httpx
import pytest

from src.application.dto.challenge import SubmissionEvaluation
from src.domain.exceptions.errors import AppError, ErrorCode
from src.infrastructure.ai import gemini_client
from src.infrastructure.ai.gemini_client import GeminiClient
from src.infrastructure.ai.gemini_evaluator import GeminiEvaluatorService
from src.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

KEY = "test-gemini-key"
MODEL = "test-model"
VALID = {"technical_score": 70, "reasoning_score": 60, "initial_question": "Why a LEFT JOIN?"}


def gemini_reply(output: dict[str, object]) -> httpx.Response:
    text = json.dumps(output)
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


class Provider:
    """Fake Gemini endpoint: answers the queued responses in order and records every request."""

    def __init__(self, *responses: httpx.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gemini_client, "RETRY_DELAYS", (0.0, 0.0))


def evaluator(provider: Provider) -> GeminiEvaluatorService:
    return GeminiEvaluatorService(GeminiClient(KEY, MODEL, transport=httpx.MockTransport(provider)))


async def evaluate(service: GeminiEvaluatorService) -> SubmissionEvaluation:
    return await service.evaluate_submission(
        scenario="Orders per day",
        solution_code="select 1",
        paste_count=0,
        tab_switches=0,
        time_spent_seconds=10.0,
        sandbox_success=True,
        sandbox_error=None,
    )


async def test_br007_score_outside_0_to_100_never_becomes_a_score() -> None:
    provider = Provider(*(gemini_reply({**VALID, "technical_score": 150}) for _ in range(3)))

    with pytest.raises(AppError) as refused:
        await evaluate(evaluator(provider))

    assert refused.value.code is ErrorCode.SERVICE_UNAVAILABLE
    assert len(provider.requests) == 3  # the first call plus at most 2 retries (ADR 0001)


async def test_br007_missing_score_is_not_filled_with_a_default() -> None:
    incomplete = {"technical_score": 70, "initial_question": "Why?"}
    provider = Provider(*(gemini_reply(incomplete) for _ in range(3)))

    with pytest.raises(AppError):
        await evaluate(evaluator(provider))


async def test_failed_call_is_retried_and_valid_output_is_used() -> None:
    provider = Provider(httpx.Response(500), gemini_reply(VALID))

    result = await evaluate(evaluator(provider))

    assert result.technical_score == 70
    assert len(provider.requests) == 2


async def test_model_comes_from_config_and_key_stays_out_of_the_url() -> None:
    provider = Provider(gemini_reply(VALID))

    await evaluate(evaluator(provider))

    request = provider.requests[0]
    assert f"/models/{MODEL}:generateContent" in str(request.url)
    assert KEY not in str(request.url)
    assert request.headers["x-goog-api-key"] == KEY


def test_without_a_model_id_the_ai_routes_stay_off() -> None:
    app = create_app(make_settings(gemini_api_key=KEY))
    assert app.state.challenge_generator is None
    assert app.state.submission_evaluator is None
