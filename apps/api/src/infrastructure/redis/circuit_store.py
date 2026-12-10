from redis.asyncio import Redis

from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed


class RedisCircuitStore:
    """A provider's circuit is open while its open key exists (ADR 0001).

    The cool-down key, shorter, holds off the probe's trial call; the open key's own expiry is only a safety
    limit, so a circuit closes even if the probe never runs.
    """

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def is_open(self, provider: str) -> bool:
        async with fail_closed():
            return bool(await self._redis.exists(keys.ai_circuit_open(provider)))

    async def open(self, provider: str, *, cooldown_seconds: int, max_open_seconds: int) -> None:
        async with fail_closed():
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.set(keys.ai_circuit_open(provider), "1", ex=max_open_seconds)
                pipe.set(keys.ai_circuit_cooldown(provider), "1", ex=cooldown_seconds)
                await pipe.execute()

    async def due_for_trial(self, provider: str) -> bool:
        async with fail_closed():
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.exists(keys.ai_circuit_open(provider))
                pipe.exists(keys.ai_circuit_cooldown(provider))
                is_open, cooling_down = await pipe.execute()
        return bool(is_open) and not cooling_down

    async def close(self, provider: str) -> None:
        async with fail_closed():
            await self._redis.delete(keys.ai_circuit_open(provider), keys.ai_circuit_cooldown(provider))
