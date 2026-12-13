"""Groq behind the same guard as Gemini, the fallback between them and the three configurations (ADR 0001).

The amendment of 2026-12-08 asks the tests to cover Gemini only, Groq only and both with the fallback. Fake
endpoints stand in for both providers; the real models are never called.
"""

import json
from typing import Annotated

import httpx
import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from pydantic import Field, ValidationError

from src.application.dto.challenge import PythonPartContent, TypeScriptPartContent
from src.application.ports.ai import AiInvalidOutput, AiUnavailable, ModelsFor, TextModel
from src.application.services import ai_output
from src.application.services.ai_output import validated_any
from src.application.services.ai_resilience import AiLimits, failures_key, guarded_in_order
from src.application.services.evaluation_content import StrictSchema
from src.domain.value_objects.track import Track
from src.infrastructure.ai import evaluation_schemas
from src.infrastructure.ai.gemini_challenge import (
    SYSTEM_PROMPTS,
    AiEngineerChallengePayload,
    DataEngineerChallengePayload,
    GeminiChallengeService,
)
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.infrastructure.ai.groq_client import URL as GROQ_URL
from src.infrastructure.ai.groq_client import GroqTextModel
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.infrastructure.redis.circuit_store import RedisCircuitStore
from src.main import ai_providers, build_ai
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

GEMINI_KEY = "test-gemini-key"
GROQ_KEY = "test-groq-key"
GROQ_MODEL = "test-llama"
VALID = {"technical_score": 70, "reasoning_score": 60, "initial_question": "Why a LEFT JOIN?"}
INVALID = {**VALID, "technical_score": 150}
LIMITS = AiLimits(
    failure_threshold=3,
    cooldown_seconds=60,
    max_open_seconds=900,
    calls_per_minute=100,
    calls_per_assessment=100,
)
BOTH = {"gemini": LIMITS, "groq": LIMITS}
ORDERS = {"name": "orders", "columns": [{"name": "id", "sql_type": "INTEGER"}], "rows": [["1"], ["2"]]}
HIDDEN_DATASETS = [
    {"edge_case": f"{count} orders", "tables": [{**ORDERS, "rows": [[str(n)] for n in range(count)]}]}
    for count in (0, 1, 3, 4)
]
SQL_PART = {
    "statement": "Count the orders per day",
    "starter_code": "SELECT 1",
    "expected_solution": "SELECT count(*) FROM orders",
    "prepared_questions": ["Why count(*)?", "What if a day has no orders?"],
    "row_order_matters": False,
    "visible_tables": [ORDERS],
    "hidden_datasets": HIDDEN_DATASETS,
}
# A valid Data Engineer challenge: 2 parts with 2 prepared questions each.
CHALLENGE = {"scenario": "Orders per day", "parts": [SQL_PART, SQL_PART]}


def code_part(extension: str) -> dict[str, object]:
    """A valid Full Stack (`ts`) or AI Engineer (`py`) part: the candidate edits `solution.<extension>`."""
    return {
        "statement": "Read the invoice total from the model's answer",
        "starter_code": "starter",
        "expected_solution": "solved",
        "prepared_questions": ["Why validate the answer?", "What if the total is missing?"],
        "files": [{"path": f"model.{extension}", "content": "fake model"}],
        "visible_tests": [{"path": f"test_total.{extension}", "content": "visible"}],
        "hidden_tests": [{"path": f"test_case{n}.{extension}", "content": f"hidden {n}"} for n in range(4)],
    }


def groq_reply(output: dict[str, object] | None) -> httpx.Response:
    content = None if output is None else json.dumps(output)
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


def gemini_reply(output: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(output)}]}}]})


class Provider:
    """Fake endpoint: answers the queued responses in order and records every request."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


@pytest.fixture
def counter(redis_server: FakeServer) -> RedisAttemptCounter:
    return RedisAttemptCounter(FakeAsyncRedis(server=redis_server, decode_responses=True))


@pytest.fixture
def circuit(redis_server: FakeServer) -> RedisCircuitStore:
    return RedisCircuitStore(FakeAsyncRedis(server=redis_server, decode_responses=True))


def groq(provider: Provider) -> GroqTextModel:
    return GroqTextModel(
        GROQ_KEY, GROQ_MODEL, json_output=True, temperature=0.3, transport=httpx.MockTransport(provider)
    )


def gemini(provider: Provider) -> GeminiTextModel:
    return GeminiTextModel(
        GEMINI_KEY,
        "test-gemini",
        response_schema=evaluation_schemas.GRADING_RESPONSE_SCHEMA,
        temperature=0.3,
        transport=httpx.MockTransport(provider),
    )


def in_order(
    models: dict[str, TextModel],
    counter: RedisAttemptCounter,
    circuit: RedisCircuitStore,
    limits: dict[str, AiLimits] = BOTH,
) -> ModelsFor:
    return guarded_in_order(models, counter=counter, circuit=circuit, limits_by_provider=limits)


class Evaluated(StrictSchema):
    """A stand-in for any validated AI step: what matters here is the providers' fallback, not the step."""

    technical_score: Annotated[int, Field(ge=0, le=100)]
    reasoning_score: Annotated[int, Field(ge=0, le=100)]
    initial_question: str


async def evaluate(models_for: ModelsFor, assessment_id: str | None = None) -> Evaluated:
    return await validated_any(models_for(assessment_id), "Grade it.", "select 1", Evaluated)


# --- Groq adapter --------------------------------------------------------------------------------------


def test_br007_a_challenge_part_with_3_hidden_datasets_is_refused() -> None:
    short = {**SQL_PART, "hidden_datasets": HIDDEN_DATASETS[:3]}

    DataEngineerChallengePayload.model_validate(CHALLENGE)
    with pytest.raises(ValidationError):
        DataEngineerChallengePayload.model_validate({**CHALLENGE, "parts": [SQL_PART, short]})


@pytest.mark.parametrize(
    ("track", "extension", "parts", "content"),
    [
        (Track.FULL_STACK_ENGINEER, "ts", 3, TypeScriptPartContent),
        (Track.AI_ENGINEER, "py", 2, PythonPartContent),
    ],
)
async def test_br002_a_code_track_generates_its_parts_with_files_and_tests(
    counter: RedisAttemptCounter,
    circuit: RedisCircuitStore,
    track: Track,
    extension: str,
    parts: int,
    content: type[TypeScriptPartContent | PythonPartContent],
) -> None:
    provider = Provider(groq_reply({"scenario": "Invoices", "parts": [code_part(extension)] * parts}))
    models_for = in_order({"groq": groq(provider)}, counter, circuit)

    challenge = await GeminiChallengeService(dict.fromkeys(Track, models_for)).generate_challenge(track)

    assert challenge.track is track
    assert len(challenge.parts) == parts
    for part in challenge.parts:
        assert isinstance(part.content, content)
        assert [test.path for test in part.content.hidden_tests] == [
            f"test_case{n}.{extension}" for n in range(4)
        ]
        assert part.prepared_questions == ("Why validate the answer?", "What if the total is missing?")


def test_br002_an_ai_engineer_challenge_of_the_wrong_shape_is_refused() -> None:
    part = code_part("py")
    hidden = part["hidden_tests"]
    assert isinstance(hidden, list)
    overwrites_the_solution = {**part, "files": [{"path": "solution.py", "content": "x"}]}

    AiEngineerChallengePayload.model_validate({"scenario": "Invoices", "parts": [part, part]})
    for parts in (
        [part],
        [part, part, part],
        [part, {**part, "hidden_tests": hidden[:3]}],
        [part, overwrites_the_solution],
    ):
        with pytest.raises(ValidationError):
            AiEngineerChallengePayload.model_validate({"scenario": "Invoices", "parts": parts})


def test_br003_the_ai_engineer_prompt_forbids_the_network_and_a_real_model() -> None:
    prompt = SYSTEM_PROMPTS[Track.AI_ENGINEER]
    assert "never calls a real model or the network" in prompt
    assert "solution.py" in prompt


@pytest.mark.parametrize("track", Track)
def test_br002_every_prompt_asks_for_portuguese_texts_and_english_code(track: Track) -> None:
    prompt = " ".join(SYSTEM_PROMPTS[track].split())
    assert 'Write "scenario", "statement" and "prepared_questions" in Brazilian Portuguese' in prompt
    assert "Identifiers, file names, table names and column names are in English" in prompt


async def test_groq_request_carries_model_messages_and_json_mode_with_the_key_out_of_the_url() -> None:
    provider = Provider(groq_reply(VALID))

    assert await groq(provider).complete("the rules", "the candidate's code") == json.dumps(VALID)

    request = provider.requests[0]
    assert str(request.url) == GROQ_URL
    assert GROQ_KEY not in str(request.url)
    assert request.headers["authorization"] == f"Bearer {GROQ_KEY}"
    body: dict[str, object] = json.loads(request.content)
    assert body["model"] == GROQ_MODEL
    assert body["messages"] == [
        {"role": "system", "content": "the rules"},
        {"role": "user", "content": "the candidate's code"},
    ]
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == 0.3


async def test_groq_probe_model_asks_plain_text() -> None:
    provider = Provider(groq_reply({"ok": True}))

    await GroqTextModel(GROQ_KEY, GROQ_MODEL, transport=httpx.MockTransport(provider)).complete("s", "u")

    body = json.loads(provider.requests[0].content)
    assert "response_format" not in body
    assert "temperature" not in body


async def test_groq_null_or_empty_content_is_invalid_output_never_text() -> None:
    for answer in (groq_reply(None), httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})):
        with pytest.raises(AiInvalidOutput):
            await groq(Provider(answer)).complete("s", "u")


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(500), httpx.Response(503), httpx.Response(429), httpx.ConnectTimeout("timed out")],
    ids=["500", "503", "429", "timeout"],
)
async def test_adr0001_groq_availability_failures_open_its_circuit(
    failure: httpx.Response | Exception, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    provider = Provider(failure, failure, failure)

    with pytest.raises(AiUnavailable):
        await evaluate(in_order({"groq": groq(provider)}, counter, circuit))

    assert len(provider.requests) == 3
    assert await circuit.is_open("groq")
    with pytest.raises(AiUnavailable):
        await evaluate(in_order({"groq": groq(provider)}, counter, circuit))
    assert len(provider.requests) == 3  # open: skipped, no request


@pytest.mark.parametrize(
    "answer",
    [httpx.Response(400), httpx.Response(422), groq_reply(None), groq_reply(INVALID)],
    ids=["json-mode-failed-400", "422", "null-content", "schema-invalid"],
)
async def test_adr0001_groq_unusable_answer_is_retried_but_never_counted(
    answer: httpx.Response, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    provider = Provider(answer, answer, answer)

    with pytest.raises(AiUnavailable):
        await evaluate(in_order({"groq": groq(provider)}, counter, circuit))

    assert len(provider.requests) == 3  # the first call plus at most 2 retries
    assert await counter.count(failures_key("groq")) == 0
    assert not await circuit.is_open("groq")


@pytest.mark.parametrize("status", [401, 403, 404, 413])
async def test_adr0001_groq_rejected_request_is_not_retried_or_counted(
    status: int, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    provider = Provider(httpx.Response(status))

    with pytest.raises(AiUnavailable):
        await evaluate(in_order({"groq": groq(provider)}, counter, circuit))

    assert len(provider.requests) == 1
    assert await counter.count(failures_key("groq")) == 0


# --- The three configurations --------------------------------------------------------------------------


def test_adr0001_a_provider_is_on_only_with_both_its_key_and_its_model() -> None:
    assert list(ai_providers(make_settings())) == []
    assert list(ai_providers(make_settings(groq_api_key=GROQ_KEY))) == []
    assert list(ai_providers(make_settings(gemini_model="m", groq_model="m"))) == []


@pytest.mark.parametrize(
    ("overrides", "order"),
    [
        ({"gemini_api_key": GEMINI_KEY, "gemini_model": "m"}, ["gemini"]),
        ({"groq_api_key": GROQ_KEY, "groq_model": "m"}, ["groq"]),
        (
            {"gemini_api_key": GEMINI_KEY, "gemini_model": "m", "groq_api_key": GROQ_KEY, "groq_model": "m"},
            ["gemini", "groq"],
        ),
    ],
    ids=["gemini-only", "groq-only", "both-gemini-first"],
)
def test_adr0001_configured_providers_in_generation_and_grading_order(
    overrides: dict[str, object], order: list[str]
) -> None:
    assert list(ai_providers(make_settings(**overrides))) == order


async def test_adr0001_groq_only_generates_the_challenge(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    provider = Provider(groq_reply(CHALLENGE))
    models_for = in_order({"groq": groq(provider)}, counter, circuit)

    generated = await GeminiChallengeService(dict.fromkeys(Track, models_for)).generate_challenge(
        Track.DATA_ENGINEER
    )

    assert generated.scenario == "Orders per day"
    assert len(provider.requests) == 1


async def test_adr0001_both_gemini_down_falls_back_to_groq(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    down = Provider(httpx.Response(503), httpx.Response(503), httpx.Response(503))
    up = Provider(groq_reply(VALID))

    result = await evaluate(in_order({"gemini": gemini(down), "groq": groq(up)}, counter, circuit))

    assert result.technical_score == 70
    assert len(down.requests) == 3  # Gemini had its retries before the fallback
    assert len(up.requests) == 1


async def test_adr0001_both_open_gemini_circuit_goes_straight_to_groq(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    await circuit.open("gemini", cooldown_seconds=60, max_open_seconds=900)
    skipped = Provider()
    up = Provider(groq_reply(VALID))

    result = await evaluate(in_order({"gemini": gemini(skipped), "groq": groq(up)}, counter, circuit))

    assert result.technical_score == 70
    assert skipped.requests == []


async def test_adr0001_both_valid_gemini_answer_never_calls_groq(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    up = Provider(gemini_reply(VALID))
    unused = Provider()

    await evaluate(in_order({"gemini": gemini(up), "groq": groq(unused)}, counter, circuit))

    assert unused.requests == []


async def test_adr0001_both_down_refuses(counter: RedisAttemptCounter, circuit: RedisCircuitStore) -> None:
    down = Provider(*(httpx.Response(503) for _ in range(3)))
    also_down = Provider(*(httpx.Response(503) for _ in range(3)))

    with pytest.raises(AiUnavailable):
        await evaluate(in_order({"gemini": gemini(down), "groq": groq(also_down)}, counter, circuit))


def test_adr0001_both_on_wires_the_services_and_the_probe() -> None:
    settings = make_settings(
        gemini_api_key=GEMINI_KEY,
        gemini_model="m",
        groq_api_key=GROQ_KEY,
        groq_model="m",
        redis_url="redis://127.0.0.1:1",
    )
    generator, evaluator, runner, _ = build_ai(settings)
    assert generator is not None
    assert evaluator is not None
    assert runner is not None
    assert runner.has_jobs


def test_adr0001_no_provider_on_leaves_the_ai_routes_off() -> None:
    assert build_ai(make_settings(redis_url="redis://127.0.0.1:1")) == (None, None, None, [])


# --- Per-assessment cap ----------------------------------------------------------------------------------


async def test_adr0001_challenge_generation_passes_the_assessment_id_to_the_guard() -> None:
    seen: list[str | None] = []

    class Answers:
        async def complete(self, system: str, user: str) -> str:
            return json.dumps(CHALLENGE)

    def models_for(assessment_id: str | None) -> list[TextModel]:
        seen.append(assessment_id)
        return [Answers()]

    await GeminiChallengeService(dict.fromkeys(Track, models_for)).generate_challenge(
        Track.DATA_ENGINEER, assessment_id="a-1"
    )

    assert seen == ["a-1"]


async def test_adr0001_the_assessment_id_reaches_the_guard_and_its_cap_counts_both_providers(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    capped = AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=100,
        calls_per_assessment=2,
    )
    gemini_down = Provider(httpx.Response(503), httpx.Response(503))
    groq_up = Provider(groq_reply(VALID), groq_reply(VALID))
    models_for = in_order(
        {"gemini": gemini(gemini_down), "groq": groq(groq_up)},
        counter,
        circuit,
        limits={"gemini": capped, "groq": capped},
    )

    # One call to Gemini (it fails) and one to Groq spend the assessment's two calls.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ai_output, "RETRY_DELAYS", ())
        await evaluate(models_for, assessment_id="a-1")
        with pytest.raises(AiUnavailable):
            await evaluate(models_for, assessment_id="a-1")
        # Another assessment has its own cap.
        assert (await evaluate(models_for, assessment_id="a-2")).technical_score == 70

    # The refused call reached neither provider: one request each for a-1 and a-2.
    assert len(gemini_down.requests) == 2
    assert len(groq_up.requests) == 2
