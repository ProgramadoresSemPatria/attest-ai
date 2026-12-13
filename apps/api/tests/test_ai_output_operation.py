"""`validated` and `validated_any` in one AI operation: semantic regeneration, shared limits (BR-007)."""

import asyncio
import logging
from contextlib import AbstractContextManager

import pytest
from pydantic import BaseModel, ConfigDict

from src.application.ports.ai import AiInvalidOutput, AiOutputRejected, AiRefused, AiUnavailable
from src.application.services import ai_output
from src.application.services.ai_operation import (
    DEFAULT_MAX_REQUESTS,
    AiOperation,
    ai_operation,
    current_ai_operation,
)
from src.application.services.ai_output import validated, validated_any

pytestmark = pytest.mark.anyio

CANARY = "candidate-canary-7f3a"
SYSTEM = "system prompt"
USER = "user prompt"
VALID = '{"line": 3, "question": "why?"}'
CITES_NOTHING = f'{{"line": 0, "question": "{CANARY}"}}'
WRONG_TYPE = f'{{"line": "3", "question": "{CANARY}"}}'


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line: int
    question: str


def cites_a_line(answer: Question) -> None:
    if answer.line < 1:
        raise AiOutputRejected("missing_citation")


type Answer = str | Exception


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class FakeModel:
    """A `TextModel` that spends one request of the operation per call, like the HTTP clients.

    It gives its answers in order and repeats the last one; an exception is raised.
    """

    def __init__(self, *answers: Answer) -> None:
        self._answers = answers
        self.calls: list[tuple[str, str]] = []
        self.operations: list[AiOperation | None] = []

    async def complete(self, system: str, user: str) -> str:
        operation = current_ai_operation()
        self.operations.append(operation)
        assert operation is not None, "every model call must run inside an AI operation"
        if not operation.reserve_request():
            raise AiRefused("fake")
        self.calls.append((system, user))
        answer = self._answers[min(len(self.calls), len(self._answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


def operation(
    clock: FakeClock | None = None, *, timeout: float = 60, requests: int = 20
) -> AbstractContextManager[AiOperation]:
    clock = clock or FakeClock()
    return ai_operation(timeout_seconds=timeout, max_requests=requests, clock=clock, sleep=clock.sleep)


# Semantic checks


async def test_an_accepted_answer_is_returned_after_one_request() -> None:
    model = FakeModel(VALID)

    answer = await validated(model, SYSTEM, USER, Question, check=cites_a_line)

    assert answer == Question(line=3, question="why?")
    assert model.calls == [(SYSTEM, USER)]


async def test_a_rejected_answer_is_requested_again_with_the_same_prompts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    model = FakeModel(CITES_NOTHING, VALID)

    answer = await validated(model, SYSTEM, USER, Question, check=cites_a_line)

    assert answer.line == 3
    assert model.calls == [(SYSTEM, USER), (SYSTEM, USER)]
    assert "AI attempt discarded: AiOutputRejected reason=missing_citation" in caplog.text
    assert CANARY not in caplog.text


async def test_repeated_rejection_ends_unavailable_and_carries_no_answer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    model = FakeModel(CITES_NOTHING)

    with pytest.raises(AiUnavailable) as caught:
        await validated(model, SYSTEM, USER, Question, check=cites_a_line)

    assert len(model.calls) == 3
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None
    assert CANARY not in f"{caught.value!r} {caught.value.args}"
    assert CANARY not in caplog.text


async def test_a_check_error_that_is_not_a_rejection_propagates_without_another_request() -> None:
    def broken(answer: Question) -> None:
        raise LookupError("a bug in the check")

    first, second = FakeModel(VALID), FakeModel(VALID)

    with pytest.raises(LookupError):
        await validated_any([first, second], SYSTEM, USER, Question, check=broken)

    assert len(first.calls) == 1
    assert second.calls == []


async def test_unusable_and_malformed_answers_are_requested_again_too() -> None:
    model = FakeModel("{", AiInvalidOutput("fake"), VALID)

    answer = await validated(model, SYSTEM, USER, Question, check=cites_a_line)

    assert answer.line == 3
    assert len(model.calls) == 3


async def test_strict_validation_rejects_a_string_for_an_int() -> None:
    model = FakeModel(WRONG_TYPE, VALID)

    answer = await validated(model, SYSTEM, USER, Question)

    assert answer.line == 3
    assert len(model.calls) == 2


@pytest.mark.parametrize("reason", ["", "has space", "x" * 64, f"echo {CANARY}"])
def test_a_rejection_reason_must_be_an_identifier(reason: str) -> None:
    with pytest.raises(ValueError, match="identifier"):
        AiOutputRejected(reason)


# One operation for retries, regeneration and fallback


async def test_regeneration_and_fallback_share_one_request_budget() -> None:
    first, second = FakeModel(CITES_NOTHING), FakeModel(CITES_NOTHING)

    with operation(requests=4) as op, pytest.raises(AiUnavailable):
        await validated_any([first, second], SYSTEM, USER, Question, check=cites_a_line)

    assert (len(first.calls), len(second.calls)) == (3, 1)
    assert op.requests_made == 4


async def test_failures_of_every_kind_draw_from_the_same_budget() -> None:
    first = FakeModel(AiUnavailable("fake"), "{", CITES_NOTHING)
    second = FakeModel(VALID)

    with operation(requests=4) as op:
        answer = await validated_any([first, second], SYSTEM, USER, Question, check=cites_a_line)

    assert answer.line == 3
    assert (len(first.calls), len(second.calls)) == (3, 1)
    assert op.requests_made == 4


async def test_a_spent_operation_stops_the_fallback() -> None:
    first, second = FakeModel(AiUnavailable("fake")), FakeModel(VALID)

    with operation(requests=3), pytest.raises(AiUnavailable):
        await validated_any([first, second], SYSTEM, USER, Question)

    assert len(first.calls) == 3
    assert second.operations == []


async def test_a_direct_call_is_bounded_by_one_default_operation() -> None:
    models = [FakeModel(AiUnavailable("fake")) for _ in range(3)]

    with pytest.raises(AiUnavailable):
        await validated_any(models, SYSTEM, USER, Question)

    # The defaults cover the whole fallback, not each provider: 6 requests, never 9.
    assert sum(len(model.calls) for model in models) == DEFAULT_MAX_REQUESTS
    assert len({id(op) for model in models for op in model.operations}) == 1
    assert current_ai_operation() is None


async def test_a_caller_operation_overrides_the_defaults_and_is_joined() -> None:
    model = FakeModel(VALID)

    with operation(requests=1) as op:
        await validated_any([model], SYSTEM, USER, Question)

    assert model.operations == [op]


# Waits and the deadline


async def test_retry_after_replaces_the_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (1.0, 2.0))
    clock = FakeClock()
    model = FakeModel(AiUnavailable("fake", retry_after=4.0), VALID)

    with operation(clock):
        await validated(model, SYSTEM, USER, Question)

    assert clock.slept == [4.0]


async def test_a_retry_after_past_the_deadline_moves_on_without_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (1.0, 2.0))
    clock = FakeClock()
    first = FakeModel(AiUnavailable("fake", retry_after=30.0))
    second = FakeModel(VALID)

    with operation(clock, timeout=10):
        answer = await validated_any([first, second], SYSTEM, USER, Question)

    assert answer.line == 3
    assert clock.slept == []
    assert (len(first.calls), len(second.calls)) == (1, 1)


async def test_the_deadline_ends_the_retries_during_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (1.0, 2.0))
    clock = FakeClock()
    model = FakeModel(AiUnavailable("fake"))

    with operation(clock, timeout=2.5), pytest.raises(AiUnavailable):
        await validated(model, SYSTEM, USER, Question)

    # 1 s fits; 2 s would pass the 1.5 s left.
    assert clock.slept == [1.0]
    assert len(model.calls) == 2


async def test_a_refusal_is_not_retried() -> None:
    model = FakeModel(AiRefused("fake"), VALID)

    with pytest.raises(AiRefused):
        await validated(model, SYSTEM, USER, Question)

    assert len(model.calls) == 1


# Lifetime


async def test_concurrent_calls_never_share_a_budget() -> None:
    async def run() -> int:
        model = FakeModel(AiUnavailable("fake"))
        with operation(requests=2), pytest.raises(AiUnavailable):
            await validated_any([model], SYSTEM, USER, Question)
        return len(model.calls)

    assert list(await asyncio.gather(run(), run(), run())) == [2, 2, 2]


async def test_cancellation_propagates_and_leaves_no_operation() -> None:
    started = asyncio.Event()
    seen_after: list[AiOperation | None] = []

    class Hanging:
        async def complete(self, system: str, user: str) -> str:
            started.set()
            await asyncio.Event().wait()
            return VALID

    async def run() -> None:
        try:
            await validated_any([Hanging()], SYSTEM, USER, Question)
        finally:
            seen_after.append(current_ai_operation())

    task = asyncio.create_task(run())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert seen_after == [None]
