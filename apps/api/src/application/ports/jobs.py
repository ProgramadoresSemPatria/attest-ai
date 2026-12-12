from typing import Protocol


class JobLock(Protocol):
    async def acquire(self, name: str, seconds: int) -> bool:
        """True when this instance may run the job `name` now.

        The lock is not released after the run: its expiry after `seconds` is the schedule shared by every
        API instance, so at most one instance runs the job per interval. Implementations fail closed: when
        the store is down they raise `AppError(SERVICE_UNAVAILABLE)`.
        """
        ...
