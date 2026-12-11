from redis.asyncio import Redis

from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed


class RedisJobLock:
    """One key per job, set only if absent; it is never deleted, so its expiry spaces the runs."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def acquire(self, name: str, seconds: int) -> bool:
        async with fail_closed():
            return bool(await self._redis.set(keys.job_lock(name), "1", nx=True, ex=seconds))
