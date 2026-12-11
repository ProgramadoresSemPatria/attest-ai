"""ADR 0001 (amendment of 2026-12-09): circuit breaker per provider, AI rate limit, probe and job runner.

Redis is fakeredis; the providers are fakes. Each test names the ADR 0001 rule it holds.
"""

import asyncio
from collections.abc import Callable

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from pydantic import ValidationError

from src.application.ports.ai import AiUnavailable, TextModel
from src.application.ports.ai_resilience import AiRateLimited
from src.application.services.ai_circuit_probe import PROBE_SYSTEM, PROBE_USER, AiCircuitProbe
from src.application.services.ai_resilience import AiLimits, assessment_key, budget_key, failures_key, guard
from src.domain.exceptions.errors import AppError, ErrorCode
from src.infrastructure.jobs.runner import JobRunner
from src.infrastructure.redis import keys
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.infrastructure.redis.circuit_store import RedisCircuitStore
from src.infrastructure.redis.job_lock import RedisJobLock
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

LIMITS = AiLimits(
    failure_threshold=3,
    cooldown_seconds=60,
    max_open_seconds=900,
    calls_per_minute=100,
    calls_per_assessment=100,
)


class FakeModel:
    """A provider: answers "ok", or raises what `fail_with` returns; records every call."""

    def __init__(self, fail_with: Callable[[], Exception] | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_with = fail_with

    async def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if self.fail_with is not None:
            raise self.fail_with()
        return "ok"


@pytest.fixture
def redis(redis_server: FakeServer) -> FakeAsyncRedis:
    return FakeAsyncRedis(server=redis_server, decode_responses=True)


@pytest.fixture
def counter(redis: FakeAsyncRedis) -> RedisAttemptCounter:
    return RedisAttemptCounter(redis)


@pytest.fixture
def circuit(redis: FakeAsyncRedis) -> RedisCircuitStore:
    return RedisCircuitStore(redis)


def guarded(
    model: FakeModel,
    counter: RedisAttemptCounter,
    circuit: RedisCircuitStore,
    *,
    provider: str = "gemini",
    limits: AiLimits = LIMITS,
    assessment_id: str | None = None,
) -> TextModel:
    return guard(
        model, provider=provider, counter=counter, circuit=circuit, limits=limits, assessment_id=assessment_id
    )


async def fail_times(model: TextModel, times: int) -> None:
    for _ in range(times):
        with pytest.raises(AiUnavailable):
            await model.complete("s", "u")


# --- Guard: circuit breaker --------------------------------------------------------------------------


async def test_adr0001_closed_circuit_passes_the_call_through(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()

    assert await guarded(model, counter, circuit).complete("system", "user") == "ok"
    assert model.calls == [("system", "user")]


async def test_adr0001_circuit_opens_at_the_threshold_and_then_skips_the_provider(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel(fail_with=lambda: AiUnavailable("gemini"))
    ai = guarded(model, counter, circuit)

    await fail_times(ai, LIMITS.failure_threshold - 1)
    assert not await circuit.is_open("gemini")

    await fail_times(ai, 1)
    assert await circuit.is_open("gemini")

    calls_before = len(model.calls)
    await fail_times(ai, 1)
    assert len(model.calls) == calls_before  # open: refused without calling the provider


async def test_adr0001_a_success_resets_the_failure_count(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel(fail_with=lambda: AiUnavailable("gemini"))
    ai = guarded(model, counter, circuit)

    await fail_times(ai, LIMITS.failure_threshold - 1)
    model.fail_with = None
    await ai.complete("s", "u")
    model.fail_with = lambda: AiUnavailable("gemini")
    await fail_times(ai, LIMITS.failure_threshold - 1)

    assert not await circuit.is_open("gemini")


async def test_adr0001_an_output_error_never_opens_the_circuit(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    # An output that fails its schema is not an availability failure: the guard lets it through uncounted.
    model = FakeModel(fail_with=lambda: ValueError("invalid output"))
    ai = guarded(model, counter, circuit)

    for _ in range(LIMITS.failure_threshold * 2):
        with pytest.raises(ValueError, match="invalid output"):
            await ai.complete("s", "u")

    assert not await circuit.is_open("gemini")
    assert await counter.count(failures_key("gemini")) == 0


async def test_adr0001_circuits_are_per_provider(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    await fail_times(
        guarded(FakeModel(fail_with=lambda: AiUnavailable("gemini")), counter, circuit),
        LIMITS.failure_threshold,
    )

    assert await guarded(FakeModel(), counter, circuit, provider="groq").complete("s", "u") == "ok"


# --- Guard: AI rate limit ----------------------------------------------------------------------------


async def test_adr0001_per_minute_budget_refuses_before_the_provider_and_never_opens_the_circuit(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()
    limits = AiLimits(
        failure_threshold=1,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=2,
        calls_per_assessment=100,
    )
    ai = guarded(model, counter, circuit, limits=limits)

    await ai.complete("s", "u")
    await ai.complete("s", "u")
    with pytest.raises(AiRateLimited):
        await ai.complete("s", "u")

    assert len(model.calls) == 2
    assert not await circuit.is_open("gemini")


async def test_adr0001_per_assessment_cap_is_shared_by_both_providers(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    limits = AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=100,
        calls_per_assessment=3,
    )
    gemini = guarded(FakeModel(), counter, circuit, limits=limits, assessment_id="a-1")
    groq = guarded(FakeModel(), counter, circuit, provider="groq", limits=limits, assessment_id="a-1")
    other = guarded(FakeModel(), counter, circuit, limits=limits, assessment_id="a-2")

    await gemini.complete("s", "u")
    await groq.complete("s", "u")
    await gemini.complete("s", "u")
    with pytest.raises(AiRateLimited):
        await groq.complete("s", "u")

    assert await other.complete("s", "u") == "ok"


async def test_adr0001_call_refused_by_the_assessment_cap_spends_no_per_minute_budget(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    # The budget is shared by every candidate: one assessment at its cap must not spend the others' calls.
    limits = AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=100,
        calls_per_assessment=1,
    )
    model = FakeModel()
    ai = guarded(model, counter, circuit, limits=limits, assessment_id="a-1")
    await ai.complete("s", "u")

    for _ in range(3):
        with pytest.raises(AiRateLimited):
            await ai.complete("s", "u")

    assert len(model.calls) == 1
    assert await counter.count(budget_key("gemini")) == 1


async def test_adr0001_call_refused_by_the_per_minute_budget_spends_no_assessment_cap(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    limits = AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=1,
        calls_per_assessment=100,
    )
    ai = guarded(FakeModel(), counter, circuit, limits=limits, assessment_id="a-1")
    await ai.complete("s", "u")

    with pytest.raises(AiRateLimited):
        await ai.complete("s", "u")

    assert await counter.count(assessment_key("a-1")) == 1


# --- Guard: Redis down (fail closed) -----------------------------------------------------------------


async def test_adr0001_redis_down_counts_the_provider_as_unavailable(
    redis_server: FakeServer, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()
    redis_server.connected = False

    with pytest.raises(AiUnavailable):
        await guarded(model, counter, circuit).complete("s", "u")

    assert model.calls == []


async def test_adr0001_redis_down_after_the_call_keeps_the_providers_answer(
    redis_server: FakeServer, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    class DropsRedis(FakeModel):
        async def complete(self, system: str, user: str) -> str:
            redis_server.connected = False
            return await super().complete(system, user)

    assert await guarded(DropsRedis(), counter, circuit).complete("s", "u") == "ok"


async def test_adr0001_redis_down_after_a_failure_still_reports_unavailable(
    redis_server: FakeServer, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    def drop_redis_and_fail() -> Exception:
        redis_server.connected = False
        return AiUnavailable("gemini")

    with pytest.raises(AiUnavailable):
        await guarded(FakeModel(fail_with=drop_redis_and_fail), counter, circuit).complete("s", "u")


# --- Probe -------------------------------------------------------------------------------------------


def probe_for(
    model: FakeModel,
    counter: RedisAttemptCounter,
    circuit: RedisCircuitStore,
    limits: AiLimits = LIMITS,
) -> AiCircuitProbe:
    return AiCircuitProbe(
        models={"gemini": model}, circuit=circuit, counter=counter, limits_by_provider={"gemini": limits}
    )


async def open_past_cooldown(
    redis: FakeAsyncRedis, circuit: RedisCircuitStore, provider: str = "gemini"
) -> None:
    await circuit.open(
        provider, cooldown_seconds=LIMITS.cooldown_seconds, max_open_seconds=LIMITS.max_open_seconds
    )
    await redis.delete(keys.ai_circuit_cooldown(provider))  # the cool-down is over


async def test_adr0001_probe_leaves_a_closed_circuit_alone(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()

    await probe_for(model, counter, circuit).run()

    assert model.calls == []


async def test_adr0001_probe_waits_for_the_cooldown(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()
    await circuit.open("gemini", cooldown_seconds=60, max_open_seconds=900)

    await probe_for(model, counter, circuit).run()

    assert model.calls == []
    assert await circuit.is_open("gemini")


async def test_adr0001_successful_trial_closes_the_circuit_with_a_fixed_prompt(
    redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()
    await counter.increment(failures_key("gemini"), 180)
    await open_past_cooldown(redis, circuit)

    await probe_for(model, counter, circuit).run()

    assert model.calls == [(PROBE_SYSTEM, PROBE_USER)]  # no candidate content in a trial
    assert not await circuit.is_open("gemini")
    assert await counter.count(failures_key("gemini")) == 0


async def test_adr0001_failed_trial_keeps_the_circuit_open_for_another_cooldown(
    redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    await open_past_cooldown(redis, circuit)

    await probe_for(FakeModel(fail_with=lambda: AiUnavailable("gemini")), counter, circuit).run()

    assert await circuit.is_open("gemini")
    assert not await circuit.due_for_trial("gemini")


async def test_adr0001_unexpected_trial_error_leaves_the_circuit_as_it_is(
    redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    await open_past_cooldown(redis, circuit)

    await probe_for(FakeModel(fail_with=lambda: ValueError("boom")), counter, circuit).run()

    assert await circuit.due_for_trial("gemini")


async def test_adr0001_a_hanging_trial_does_not_starve_the_other_providers_trial(
    redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    # A Gemini trial stalled past the job's interval must not keep a recovered Groq closed off: tried one
    # after the other, every tick would end inside Gemini's call and Groq would wait for its safety limit.
    class Hangs(FakeModel):
        async def complete(self, system: str, user: str) -> str:
            self.calls.append((system, user))
            await asyncio.Event().wait()
            return "ok"

    groq = FakeModel()
    await open_past_cooldown(redis, circuit, "gemini")
    await open_past_cooldown(redis, circuit, "groq")
    probe = AiCircuitProbe(
        models={"gemini": Hangs(), "groq": groq},
        circuit=circuit,
        counter=counter,
        limits_by_provider={"gemini": LIMITS, "groq": LIMITS},
    )

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.2):  # the job runner's limit on one tick
            await probe.run()

    assert groq.calls == [(PROBE_SYSTEM, PROBE_USER)]
    assert not await circuit.is_open("groq")
    assert await circuit.is_open("gemini")


async def test_adr0001_probe_skips_the_trial_when_the_budget_is_spent(
    redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    limits = AiLimits(
        failure_threshold=3,
        cooldown_seconds=60,
        max_open_seconds=900,
        calls_per_minute=1,
        calls_per_assessment=100,
    )
    model = FakeModel()
    await guarded(FakeModel(), counter, circuit, limits=limits).complete("s", "u")  # spends the budget
    await open_past_cooldown(redis, circuit)

    await probe_for(model, counter, circuit, limits).run()

    assert model.calls == []
    assert await circuit.is_open("gemini")


async def test_adr0001_probe_with_redis_down_changes_nothing_and_does_not_raise(
    redis_server: FakeServer, redis: FakeAsyncRedis, counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    model = FakeModel()
    await open_past_cooldown(redis, circuit)
    redis_server.connected = False

    await probe_for(model, counter, circuit).run()

    assert model.calls == []
    redis_server.connected = True
    assert await circuit.due_for_trial("gemini")


def test_adr0001_probe_refuses_a_provider_without_limits(
    counter: RedisAttemptCounter, circuit: RedisCircuitStore
) -> None:
    with pytest.raises(ValueError, match="groq"):
        AiCircuitProbe(models={"groq": FakeModel()}, circuit=circuit, counter=counter, limits_by_provider={})


# --- Circuit store and job lock ----------------------------------------------------------------------


async def test_adr0001_open_circuit_expires_at_the_safety_limit(
    redis: FakeAsyncRedis, circuit: RedisCircuitStore
) -> None:
    await circuit.open("gemini", cooldown_seconds=60, max_open_seconds=900)

    assert 0 < await redis.ttl(keys.ai_circuit_cooldown("gemini")) <= 60
    assert 60 < await redis.ttl(keys.ai_circuit_open("gemini")) <= 900

    await circuit.close("gemini")
    assert not await circuit.is_open("gemini")
    assert not await circuit.due_for_trial("gemini")


async def test_adr0001_circuit_store_fails_closed_when_redis_is_down(
    redis_server: FakeServer, circuit: RedisCircuitStore
) -> None:
    redis_server.connected = False

    with pytest.raises(AppError) as raised:
        await circuit.is_open("gemini")
    assert raised.value.code is ErrorCode.SERVICE_UNAVAILABLE


async def test_adr0001_only_one_instance_gets_the_job_lock_per_interval(redis_server: FakeServer) -> None:
    first = RedisJobLock(FakeAsyncRedis(server=redis_server, decode_responses=True))
    second = RedisJobLock(FakeAsyncRedis(server=redis_server, decode_responses=True))

    assert await first.acquire("ai_circuit_probe", 30)
    assert not await second.acquire("ai_circuit_probe", 30)
    assert not await first.acquire("ai_circuit_probe", 30)


async def test_adr0001_job_lock_fails_closed_when_redis_is_down(redis_server: FakeServer) -> None:
    lock = RedisJobLock(FakeAsyncRedis(server=redis_server, decode_responses=True))
    redis_server.connected = False

    with pytest.raises(AppError) as raised:
        await lock.acquire("ai_circuit_probe", 30)
    assert raised.value.code is ErrorCode.SERVICE_UNAVAILABLE


# --- Job runner --------------------------------------------------------------------------------------


class FixedLock:
    def __init__(self, granted: bool) -> None:
        self.granted = granted

    async def acquire(self, name: str, seconds: int) -> bool:
        return self.granted


@pytest.fixture
def fast_ticks(monkeypatch: pytest.MonkeyPatch) -> None:
    """The runner waits `every_seconds` between ticks; here a tick only yields to the event loop."""
    real_sleep = asyncio.sleep

    async def no_wait(_seconds: float) -> None:
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", no_wait)  # the module the runner sleeps through


async def wait_until(condition: Callable[[], bool]) -> None:
    for _ in range(1000):
        if condition():
            return
        await asyncio.sleep(0)
    raise AssertionError("condition never held")


@pytest.mark.usefixtures("fast_ticks")
async def test_adr0001_a_failed_tick_does_not_stop_the_job() -> None:
    runs: list[int] = []

    async def job() -> None:
        runs.append(1)
        if len(runs) == 1:
            raise RuntimeError("first tick fails")

    runner = JobRunner(FixedLock(granted=True))
    runner.add("probe", 1, job)
    await runner.start()
    try:
        await wait_until(lambda: len(runs) >= 3)
    finally:
        await runner.stop()


@pytest.mark.usefixtures("fast_ticks")
async def test_adr0001_job_runs_only_when_this_instance_gets_the_lock() -> None:
    runs: list[int] = []
    lock = FixedLock(granted=False)

    async def job() -> None:
        runs.append(1)

    runner = JobRunner(lock)
    runner.add("probe", 1, job)
    await runner.start()
    try:
        for _ in range(20):
            await asyncio.sleep(0)
        assert runs == []
        lock.granted = True
        await wait_until(lambda: bool(runs))
    finally:
        await runner.stop()


async def test_adr0001_runner_refuses_a_double_start_and_a_zero_interval() -> None:
    async def job() -> None:
        return None

    runner = JobRunner(FixedLock(granted=False))
    with pytest.raises(ValueError, match="every_seconds"):
        runner.add("probe", 0, job)
    runner.add("probe", 3600, job)
    await runner.start()
    try:
        with pytest.raises(RuntimeError):
            await runner.start()
    finally:
        await runner.stop()


# --- Configuration -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field",
    [
        "ai_circuit_failure_threshold",
        "ai_circuit_cooldown_seconds",
        "ai_probe_interval_seconds",
        "ai_calls_per_assessment",
        "gemini_calls_per_minute",
        "groq_calls_per_minute",
    ],
)
def test_adr0001_ai_limits_below_one_refuse_to_boot(field: str) -> None:
    with pytest.raises(ValidationError, match=field.upper()):
        make_settings(**{field: 0})


def test_adr0001_safety_limit_must_outlast_the_cooldown() -> None:
    with pytest.raises(ValidationError, match="AI_CIRCUIT_MAX_OPEN_SECONDS"):
        make_settings(ai_circuit_cooldown_seconds=900, ai_circuit_max_open_seconds=900)
