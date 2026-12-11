"""The evaluation steps on the AI platform: one operation bounds every request (ADR 0001, BR-007).

The real Gemini and Groq adapters run over `httpx.MockTransport`, so each request is counted where the
platform counts it (the HTTP layer); the guard runs on fakeredis. No live provider is called.
"""

import asyncio
import json
import logging

import httpx
import pytest
from fakeredis import FakeAsyncRedis, FakeServer

from src.application.ports.ai import AiRefused, AiUnavailable, ModelsFor, TextModel
from src.application.services import ai_output
from src.application.services.ai_operation import (
    ai_operation,
    current_ai_operation,
    independent_ai_operation,
)
from src.application.services.ai_resilience import AiLimits, assessment_key, guarded_in_order
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.domain.value_objects.report_scores import ReportScores
from src.infrastructure.ai import evaluation_schemas
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.infrastructure.ai.groq_client import GroqTextModel
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.infrastructure.redis.circuit_store import RedisCircuitStore
from src.presentation.api.ai_deadline import SYNC_AI_ROUTE_SECONDS, route_ai_operation
from tests.evaluation_fakes import evidence

pytestmark = pytest.mark.anyio


def grading(score: int, quote: str = "keeps refunds out") -> dict[str, object]:
    judgement = {"score": score, "evidence": [quote]}
    return {"technical": judgement, "reasoning": judgement, "independence": judgement}


VALID = grading(70)
UNGROUNDED = grading(100, "I benchmarked three window functions")
STRUCTURALLY_INVALID = {"technical_score": 70}


def gemini_reply(output: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(output)}]}}]})


def groq_reply(output: dict[str, object]) -> httpx.Response:
    message = {"role": "assistant", "content": json.dumps(output)}
    return httpx.Response(200, json={"choices": [{"message": message}]})


class Endpoint:
    """A fake provider endpoint: answers in order, records each request, and may advance a fake clock."""

    def __init__(
        self, *responses: httpx.Response, clock: list[float] | None = None, step: float = 0.0
    ) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []
        self._clock = clock
        self._step = step

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self._clock is not None:
            self._clock[0] += self._step
        return self.responses.pop(0)


def gemini(endpoint: Endpoint) -> GeminiTextModel:
    return GeminiTextModel(
        "test-key",
        "test-gemini",
        response_schema=evaluation_schemas.GRADING_RESPONSE_SCHEMA,
        temperature=evaluation_schemas.TEMPERATURE,
        transport=httpx.MockTransport(endpoint),
    )


def groq(endpoint: Endpoint) -> GroqTextModel:
    return GroqTextModel(
        "test-key", "test-llama", json_output=True, temperature=0.3, transport=httpx.MockTransport(endpoint)
    )


def evaluation(models_for: ModelsFor) -> AssessmentEvaluation:
    return AssessmentEvaluation(questions=models_for, grading=models_for, feedback=models_for)


def plain(*models: TextModel) -> ModelsFor:
    return lambda _assessment: list(models)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


# --- Structural and semantic regeneration share one budget ----------------------------------------------


async def test_structural_and_semantic_regeneration_draw_from_one_budget() -> None:
    endpoint = Endpoint(gemini_reply(STRUCTURALLY_INVALID), gemini_reply(UNGROUNDED), gemini_reply(VALID))

    with ai_operation(max_requests=3) as operation:
        scores = await evaluation(plain(gemini(endpoint))).grade("a-1", evidence())

    assert scores == ReportScores(technical_score=70, reasoning_score=70, independence_score=70)
    assert len(endpoint.requests) == 3
    assert operation.requests_made == 3


async def test_a_spent_budget_stops_regeneration_with_no_score() -> None:
    endpoint = Endpoint(gemini_reply(STRUCTURALLY_INVALID), gemini_reply(UNGROUNDED), gemini_reply(VALID))

    with ai_operation(max_requests=2), pytest.raises(AiUnavailable):
        await evaluation(plain(gemini(endpoint))).grade("a-1", evidence())

    assert len(endpoint.requests) == 2  # the valid third answer was never requested


# --- Provider retries and fallback share it too ----------------------------------------------------------


async def test_retries_and_fallback_share_the_budget_with_regeneration() -> None:
    down = Endpoint(httpx.Response(503), httpx.Response(503), httpx.Response(503))
    up = Endpoint(groq_reply(UNGROUNDED), groq_reply(VALID))

    with ai_operation(max_requests=5) as operation:
        scores = await evaluation(plain(gemini(down), groq(up))).grade("a-1", evidence())

    assert scores.technical_score == 70
    assert (len(down.requests), len(up.requests), operation.requests_made) == (3, 2, 5)


async def test_the_fallback_gets_only_what_the_first_provider_left() -> None:
    down = Endpoint(httpx.Response(503), httpx.Response(503), httpx.Response(503))
    up = Endpoint(groq_reply(UNGROUNDED), groq_reply(VALID))

    with ai_operation(max_requests=4), pytest.raises(AiUnavailable):
        await evaluation(plain(gemini(down), groq(up))).grade("a-1", evidence())

    assert (len(down.requests), len(up.requests)) == (3, 1)


# --- The deadline --------------------------------------------------------------------------------------


async def test_the_deadline_ends_regeneration_before_the_request_budget_does() -> None:
    clock = [0.0]
    endpoint = Endpoint(*(gemini_reply(UNGROUNDED) for _ in range(3)), clock=clock, step=10.0)

    with (
        ai_operation(timeout_seconds=15.0, max_requests=10, clock=lambda: clock[0]),
        pytest.raises(AiUnavailable),
    ):
        await evaluation(plain(gemini(endpoint))).grade("a-1", evidence())

    # The first answer at t=10 leaves 5 s: a second request is sent; at t=20 the deadline has passed.
    assert len(endpoint.requests) == 2


# --- Child tasks after the originating operation closes -----------------------------------------------


async def test_a_child_task_outliving_its_operation_stays_bound_by_it() -> None:
    clock = [0.0]
    endpoint = Endpoint(gemini_reply(VALID))
    release = asyncio.Event()
    model = gemini(endpoint)

    async def child() -> str:
        await release.wait()
        return await model.complete("system", "user")

    with ai_operation(timeout_seconds=30.0, clock=lambda: clock[0]) as operation:
        task = asyncio.create_task(child())
    assert current_ai_operation() is None  # the caller's context no longer holds it

    clock[0] = 31.0  # the originating operation's deadline has passed
    release.set()
    with pytest.raises(AiRefused):
        await task

    # The child kept the closed operation, not a fresh one with new limits: nothing was sent or counted.
    assert endpoint.requests == []
    assert operation.requests_made == 0


async def test_a_child_task_after_close_is_refused_every_request() -> None:
    endpoint = Endpoint(gemini_reply(VALID))
    release = asyncio.Event()
    model = gemini(endpoint)

    async def child() -> None:
        await release.wait()
        await model.complete("system", "user")

    with ai_operation(max_requests=5) as operation:
        task = asyncio.create_task(child())
    assert operation.closed
    release.set()
    with pytest.raises(AiRefused):
        await task

    # Closed is closed, budget and deadline left or not: nothing was sent or counted.
    assert endpoint.requests == []
    assert operation.requests_made == 0


async def test_evaluation_in_a_child_after_close_ends_unavailable_with_nothing_sent() -> None:
    endpoint = Endpoint(gemini_reply(VALID))
    release = asyncio.Event()

    async def child() -> ReportScores:
        await release.wait()
        return await evaluation(plain(gemini(endpoint))).grade("assessment-1", evidence())

    with ai_operation(max_requests=5):
        task = asyncio.create_task(child())
    release.set()
    with pytest.raises(AiUnavailable):
        await task

    assert endpoint.requests == []


async def test_a_background_evaluation_opens_its_own_operation() -> None:
    endpoint = Endpoint(gemini_reply(UNGROUNDED), gemini_reply(VALID))
    release = asyncio.Event()

    async def job() -> ReportScores:
        await release.wait()
        with independent_ai_operation(max_requests=2) as own:
            scores = await evaluation(plain(gemini(endpoint))).grade("assessment-1", evidence())
        assert own.requests_made == 2
        return scores

    with ai_operation(max_requests=1) as request:
        task = asyncio.create_task(job())
    release.set()

    assert await task == ReportScores(technical_score=70, reasoning_score=70, independence_score=70)
    assert request.requests_made == 0


# --- One synchronous route's AI operation ----------------------------------------------------------------


async def test_an_evaluation_step_joins_the_route_operation_and_its_limits() -> None:
    endpoint = Endpoint(gemini_reply(UNGROUNDED), gemini_reply(UNGROUNDED), gemini_reply(VALID))

    with route_ai_operation(max_requests=2) as operation:
        assert operation.remaining_seconds() <= SYNC_AI_ROUTE_SECONDS
        with pytest.raises(AiUnavailable):
            await evaluation(plain(gemini(endpoint))).grade("assessment-1", evidence())

    # Regeneration stopped at the route's budget (a third attempt would have been valid), not at a fresh
    # operation opened by the evaluation step.
    assert len(endpoint.requests) == 2
    assert operation.requests_made == 2
    assert operation.closed


# --- Assessment id through the guard ---------------------------------------------------------------------


@pytest.fixture
def counter(redis_server: FakeServer) -> RedisAttemptCounter:
    return RedisAttemptCounter(FakeAsyncRedis(server=redis_server, decode_responses=True))


@pytest.fixture
def circuit(redis_server: FakeServer) -> RedisCircuitStore:
    return RedisCircuitStore(FakeAsyncRedis(server=redis_server, decode_responses=True))


def limits(per_assessment: int) -> AiLimits:
    return AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=100,
        calls_per_assessment=per_assessment,
    )


async def test_every_regeneration_counts_toward_the_assessment_it_belongs_to(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    endpoint = Endpoint(gemini_reply(UNGROUNDED), gemini_reply(VALID))
    models_for = guarded_in_order(
        {"gemini": gemini(endpoint)},
        counter=counter,
        circuit=circuit,
        limits_by_provider={"gemini": limits(10)},
    )

    await evaluation(models_for).grade("a-7", evidence())

    assert await counter.count(assessment_key("a-7")) == 2
    assert await counter.count(assessment_key("a-8")) == 0


async def test_the_assessment_cap_stops_regeneration_across_both_providers(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    first = Endpoint(gemini_reply(UNGROUNDED), gemini_reply(VALID))
    second = Endpoint(groq_reply(VALID))
    capped = {"gemini": limits(1), "groq": limits(1)}
    models_for = guarded_in_order(
        {"gemini": gemini(first), "groq": groq(second)},
        counter=counter,
        circuit=circuit,
        limits_by_provider=capped,
    )

    with pytest.raises(AiUnavailable):
        await evaluation(models_for).grade("a-9", evidence())

    # One request in all: the cap refuses the regeneration and the fallback before either provider is asked.
    assert (len(first.requests), len(second.requests)) == (1, 0)


async def test_semantic_rejections_log_only_their_reason(caplog: pytest.LogCaptureFixture) -> None:
    endpoint = Endpoint(gemini_reply(UNGROUNDED), gemini_reply(VALID))

    with caplog.at_level(logging.WARNING):
        await evaluation(plain(gemini(endpoint))).grade("a-1", evidence())

    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "reason=grading_technical__ungrounded_evidence" in logged
    assert "benchmarked" not in logged
    assert "refunds" not in logged
