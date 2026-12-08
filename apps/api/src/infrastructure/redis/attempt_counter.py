from redis.asyncio import Redis

from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed


class RedisAttemptCounter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def count(self, key: str) -> int:
        async with fail_closed():
            return int(await self._redis.get(keys.attempts(key)) or 0)

    async def increment(self, key: str, window_seconds: int) -> int:
        async with fail_closed():
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(keys.attempts(key))
                pipe.expire(keys.attempts(key), window_seconds, nx=True)
                count, _ = await pipe.execute()
        return int(count)

    async def reset(self, key: str) -> None:
        async with fail_closed():
            await self._redis.delete(keys.attempts(key))
