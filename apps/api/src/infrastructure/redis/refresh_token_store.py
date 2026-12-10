from datetime import datetime
from uuid import UUID

from redis.asyncio import Redis

from src.application.ports.auth import RefreshGrant
from src.domain.policies.auth_limits import REFRESH_TOKEN_TTL
from src.infrastructure.cryptography.tokens import new_refresh_token, new_token_family, token_digest
from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed
from src.utils.time import from_micros, to_micros


class RedisRefreshTokenStore:
    """Only the SHA-256 of each token is stored: a Redis dump does not hand out sessions.

    `refresh:{digest}` holds the live token, `refresh_family:{family}` the family's current
    token, and `refresh_spent:{digest}` remembers spent tokens so a replay ends the family.
    """

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def issue(self, account_id: UUID, session_started_at: datetime, family: str | None = None) -> str:
        family = family or new_token_family()
        token = new_refresh_token()
        digest = token_digest(token)
        value = f"{account_id}:{to_micros(session_started_at)}:{family}"
        async with fail_closed():
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.set(keys.refresh(digest), value, ex=REFRESH_TOKEN_TTL)
                pipe.set(keys.refresh_family(family), digest, ex=REFRESH_TOKEN_TTL)
                await pipe.execute()
        return token

    async def consume(self, token: str) -> RefreshGrant | None:
        digest = token_digest(token)
        async with fail_closed():
            # getdel: of two requests with the same token, only one gets it.
            value = await self._redis.getdel(keys.refresh(digest))
            if value is None:
                family = await self._redis.get(keys.refresh_spent(digest))
                if family is not None:
                    await self._end_family(str(family))
                return None
            grant = _parse(str(value))
            if grant is not None:
                await self._redis.set(keys.refresh_spent(digest), grant.family, ex=REFRESH_TOKEN_TTL)
        return grant

    async def revoke(self, token: str) -> None:
        async with fail_closed():
            value = await self._redis.getdel(keys.refresh(token_digest(token)))
            grant = _parse(str(value)) if value is not None else None
            if grant is not None:
                await self._redis.delete(keys.refresh_family(grant.family))

    async def _end_family(self, family: str) -> None:
        current = await self._redis.getdel(keys.refresh_family(family))
        if current is not None:
            await self._redis.delete(keys.refresh(str(current)))


def _parse(value: str) -> RefreshGrant | None:
    try:
        account_id, started, family = value.split(":")
        return RefreshGrant(
            account_id=UUID(account_id), session_started_at=from_micros(int(started)), family=family
        )
    except (ValueError, OverflowError):
        return None
