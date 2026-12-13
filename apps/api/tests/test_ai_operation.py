"""The AI operation scope: one deadline and request budget per logical operation (ADR 0001, BR-007)."""

import asyncio

import pytest

from src.application.services.ai_operation import (
    DEFAULT_MAX_REQUESTS,
    DEFAULT_TIMEOUT_SECONDS,
    AiOperation,
    ai_operation,
    current_ai_operation,
    independent_ai_operation,
)

pytestmark = pytest.mark.anyio


class FakeClock:
    """A monotonic clock that moves only when `sleep` is awaited."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_no_operation_outside_a_scope() -> None:
    assert current_ai_operation() is None


def test_limits_are_fixed_when_the_operation_starts() -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=30, max_requests=3, clock=clock, sleep=clock.sleep) as operation:
        assert current_ai_operation() is operation
        assert operation.deadline == 1030.0
        assert (operation.remaining_seconds(), operation.remaining_requests()) == (30.0, 3)
        clock.now += 12
        assert operation.remaining_seconds() == 18.0

    assert current_ai_operation() is None


def test_defaults_bound_an_operation_nobody_configured() -> None:
    clock = FakeClock()

    with ai_operation(clock=clock) as operation:
        assert operation.remaining_seconds() == DEFAULT_TIMEOUT_SECONDS
        assert operation.remaining_requests() == DEFAULT_MAX_REQUESTS


def test_every_reserved_request_counts_until_the_budget_is_spent() -> None:
    with ai_operation(timeout_seconds=30, max_requests=2, clock=FakeClock()) as operation:
        assert [operation.reserve_request() for _ in range(4)] == [True, True, False, False]
        assert (operation.requests_made, operation.remaining_requests()) == (2, 0)
        assert operation.exhausted()


def test_no_request_is_reserved_after_the_deadline() -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=5, max_requests=3, clock=clock) as operation:
        clock.now += 5
        assert not operation.reserve_request()
        assert operation.requests_made == 0
        assert operation.exhausted()


def test_an_attempt_never_outlives_the_operation() -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=10, max_requests=3, clock=clock) as operation:
        assert operation.attempt_timeout(20) == 10
        assert operation.attempt_timeout(4) == 4
        clock.now += 8
        assert operation.attempt_timeout(4) == 2


async def test_a_pause_that_fits_waits() -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=10, max_requests=3, clock=clock, sleep=clock.sleep) as operation:
        assert await operation.pause(3)
        assert await operation.pause(0)
        assert clock.slept == [3]
        assert operation.remaining_seconds() == 7


@pytest.mark.parametrize("seconds", [7.0, 7.5, 60.0])
async def test_a_pause_that_reaches_the_deadline_does_not_wait(seconds: float) -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=10, max_requests=3, clock=clock, sleep=clock.sleep) as operation:
        clock.now += 3
        assert not await operation.pause(seconds)
        assert clock.slept == []


@pytest.mark.parametrize(("timeout", "requests"), [(0, 1), (-1, 1), (10, 0)])
def test_limits_must_allow_something(timeout: float, requests: int) -> None:
    with (
        pytest.raises(ValueError, match="positive timeout"),
        ai_operation(timeout_seconds=timeout, max_requests=requests),
    ):
        pass


def test_a_nested_scope_joins_the_running_operation_unchanged() -> None:
    clock = FakeClock()

    with ai_operation(timeout_seconds=10, max_requests=2, clock=clock) as outer:
        assert outer.reserve_request()
        clock.now += 4
        with ai_operation(timeout_seconds=100, max_requests=50, clock=clock) as inner:
            assert inner is outer
            assert (inner.remaining_seconds(), inner.remaining_requests()) == (6.0, 1)
            assert inner.reserve_request()
        assert current_ai_operation() is outer
        assert not outer.reserve_request()

    assert current_ai_operation() is None


def test_an_error_inside_the_scope_removes_the_operation() -> None:
    with pytest.raises(RuntimeError), ai_operation(timeout_seconds=10, max_requests=1):
        raise RuntimeError

    assert current_ai_operation() is None


async def test_cancellation_propagates_and_removes_the_operation() -> None:
    entered = asyncio.Event()
    seen_after: list[object] = []

    async def body() -> None:
        try:
            with ai_operation(timeout_seconds=10, max_requests=1):
                entered.set()
                await asyncio.Event().wait()
        finally:
            seen_after.append(current_ai_operation())

    task = asyncio.create_task(body())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert task.cancelled()
    assert seen_after == [None]
    assert current_ai_operation() is None


async def test_concurrent_operations_never_share_a_budget() -> None:
    both_started = asyncio.Barrier(2)

    async def run(requests: int) -> tuple[int, int]:
        with ai_operation(timeout_seconds=10, max_requests=3) as operation:
            await both_started.wait()
            reserved = sum(operation.reserve_request() for _ in range(requests))
            await asyncio.sleep(0)
            return reserved, operation.requests_made

    assert list(await asyncio.gather(run(3), run(1))) == [(3, 3), (1, 1)]
    assert current_ai_operation() is None


async def test_tasks_inside_one_operation_share_its_budget() -> None:
    with ai_operation(timeout_seconds=10, max_requests=3) as operation:

        async def reserve() -> bool:
            assert current_ai_operation() is operation
            return operation.reserve_request()

        results = await asyncio.gather(*(reserve() for _ in range(5)))

    assert sorted(results) == [False, False, True, True, True]
    assert operation.requests_made == 3


async def test_an_operation_started_in_a_task_is_not_seen_outside_it() -> None:
    async def start() -> None:
        with ai_operation(timeout_seconds=10, max_requests=1):
            await asyncio.sleep(0)

    with ai_operation(timeout_seconds=10, max_requests=1) as outer:
        await asyncio.create_task(start())
        assert current_ai_operation() is outer
    await asyncio.create_task(start())
    assert current_ai_operation() is None


# Closure


def test_the_block_that_started_an_operation_closes_it() -> None:
    with ai_operation(timeout_seconds=10, max_requests=3) as operation:
        closed_inside = operation.closed

    assert not closed_inside
    assert operation.closed
    assert operation.exhausted()
    assert not operation.reserve_request()
    assert operation.requests_made == 0


async def test_a_closed_operation_refuses_to_wait() -> None:
    clock = FakeClock()
    with ai_operation(timeout_seconds=10, max_requests=3, clock=clock, sleep=clock.sleep) as operation:
        pass

    assert not await operation.pause(1)
    assert clock.slept == []


async def test_closing_during_a_wait_ends_it_refused() -> None:
    async def sleep_then_close(seconds: float) -> None:
        operation.close()

    with ai_operation(timeout_seconds=10, max_requests=3, sleep=sleep_then_close) as operation:
        assert not await operation.pause(1)


def test_a_nested_block_never_closes_the_operation_it_joined() -> None:
    with ai_operation(timeout_seconds=10, max_requests=3) as outer:
        with ai_operation() as inner:
            assert inner is outer
        assert not outer.closed
        assert outer.reserve_request()

    assert outer.closed


def test_an_error_closes_the_operation() -> None:
    with pytest.raises(RuntimeError), ai_operation(timeout_seconds=10, max_requests=1) as operation:
        raise RuntimeError

    assert operation.closed


async def test_cancellation_closes_the_operation() -> None:
    entered = asyncio.Event()
    started: list[AiOperation] = []

    async def body() -> None:
        with ai_operation(timeout_seconds=10, max_requests=1) as operation:
            started.append(operation)
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(body())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert started[0].closed


async def test_a_task_that_outlives_its_operation_is_refused_everything() -> None:
    release = asyncio.Event()

    async def child() -> tuple[bool, bool]:
        await release.wait()
        with ai_operation() as joined:  # joins the inherited, closed operation: no fresh limits
            return joined is started, joined.reserve_request()

    with ai_operation(timeout_seconds=10, max_requests=5) as started:
        task = asyncio.create_task(child())
    release.set()

    assert await task == (True, False)
    assert started.requests_made == 0


def test_an_independent_operation_has_its_own_limits_and_restores_the_outer_one() -> None:
    with ai_operation(timeout_seconds=10, max_requests=2) as outer:
        assert outer.reserve_request()
        with independent_ai_operation(timeout_seconds=30, max_requests=5) as job:
            assert job is not outer
            assert current_ai_operation() is job
            with ai_operation() as joined:
                assert joined is job
            assert (job.remaining_requests(), job.remaining_seconds() > 10) == (5, True)
            assert job.reserve_request()
        assert job.closed
        assert current_ai_operation() is outer
        assert not outer.closed
        assert (outer.requests_made, outer.remaining_requests()) == (1, 1)


async def test_a_background_job_escapes_its_closed_inherited_operation() -> None:
    release = asyncio.Event()

    async def job() -> int:
        await release.wait()
        with independent_ai_operation(timeout_seconds=10, max_requests=2) as own:
            return sum(own.reserve_request() for _ in range(3))

    with ai_operation(timeout_seconds=10, max_requests=1) as request:
        task = asyncio.create_task(job())
    release.set()

    assert await task == 2
    assert request.requests_made == 0


@pytest.mark.parametrize(("timeout", "requests"), [(0, 1), (10, 0)])
def test_an_independent_operation_must_allow_something(timeout: float, requests: int) -> None:
    with (
        pytest.raises(ValueError, match="positive timeout"),
        independent_ai_operation(timeout_seconds=timeout, max_requests=requests),
    ):
        pass
