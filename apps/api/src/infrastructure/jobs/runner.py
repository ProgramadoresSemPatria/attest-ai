"""Background jobs run by the API process, spaced across instances by a shared lock."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

from src.application.ports.jobs import JobLock

Job = Callable[[], Awaitable[None]]

logger = logging.getLogger(__name__)


class JobRunner:
    """Runs each job every `every_seconds` on one instance at a time, until stopped.

    A tick runs the job only when this instance gets the lock, and the job may take at most one interval.
    A failed tick is logged by exception type only (its message may quote stored values) and the loop
    goes on. `start` on a running runner raises `RuntimeError`; `stop` may be called at any time.
    """

    def __init__(self, lock: JobLock) -> None:
        self._lock = lock
        self._jobs: list[tuple[str, int, Job]] = []
        self._tasks: list[asyncio.Task[None]] = []

    @property
    def has_jobs(self) -> bool:
        return bool(self._jobs)

    def add(self, name: str, every_seconds: int, job: Job) -> None:
        if every_seconds < 1:
            raise ValueError("every_seconds must be 1 or more")
        self._jobs.append((name, every_seconds, job))

    async def start(self) -> None:
        if self._tasks:
            raise RuntimeError("job runner already started")
        self._tasks = [
            asyncio.create_task(self._loop(name, every_seconds, job), name=f"job:{name}")
            for name, every_seconds, job in self._jobs
        ]

    async def stop(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _loop(self, name: str, every_seconds: int, job: Job) -> None:
        while True:
            try:
                if await self._lock.acquire(name, every_seconds):
                    async with asyncio.timeout(every_seconds):
                        await job()
            except Exception as err:  # noqa: BLE001 (one failed tick must not end the job: logged by class only)
                logger.warning("Background job failed: job=%s error=%s", name, type(err).__name__)
            await asyncio.sleep(every_seconds)
