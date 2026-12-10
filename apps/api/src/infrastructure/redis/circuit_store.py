from redis.asyncio import Redis

from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed


class RedisCircuitStore:
    """A provider's circuit is open while its key exists; the key's expiry is the cool-down (ADR 0001)."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def is_open(self, provider: str) -> bool:
        async with fail_closed():
            return bool(await self._redis.exists(keys.ai_circuit_open(provider)))

    async def open(self, provider: str, seconds: int) -> None:
        async with fail_closed():
            await self._redis.set(keys.ai_circuit_open(provider), "1", ex=seconds)

    async def close(self, provider: str) -> None:
        async with fail_closed():
            await self._redis.delete(keys.ai_circuit_open(provider))
