import hmac
from hashlib import sha256

from redis.asyncio import Redis

from src.application.ports.auth import CodeCheck, CodePurpose
from src.domain.policies.auth_limits import HOUR
from src.infrastructure.cryptography.tokens import new_code
from src.infrastructure.redis import keys
from src.infrastructure.redis.client import fail_closed


class RedisCodeStore:
    """Codes are stored as an HMAC keyed by a server secret: 6 digits are too few to hash plainly."""

    def __init__(self, redis: Redis, secret: bytes) -> None:
        self._redis = redis
        self._secret = secret

    async def issue(self, purpose: CodePurpose, email: str, ttl_seconds: int) -> str:
        code = new_code()
        async with fail_closed(), self._redis.pipeline(transaction=True) as pipe:
            pipe.set(keys.code(purpose, email), self._digest(purpose, email, code), ex=ttl_seconds)
            pipe.delete(keys.code_attempts(purpose, email))
            await pipe.execute()
        return code

    async def check(self, purpose: CodePurpose, email: str, code: str, max_attempts: int) -> CodeCheck:
        code_key = keys.code(purpose, email)
        attempts_key = keys.code_attempts(purpose, email)
        async with fail_closed():
            attempts = int(await self._redis.get(attempts_key) or 0)
            if attempts >= max_attempts:
                return CodeCheck.LOCKED
            stored = await self._redis.get(code_key)
            if stored is not None and hmac.compare_digest(str(stored), self._digest(purpose, email, code)):  # noqa: SIM102 (getdel consumes the code only once it matched)
                if await self._redis.getdel(code_key) is not None:
                    await self._redis.delete(attempts_key)
                    return CodeCheck.OK
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(attempts_key)
                pipe.expire(attempts_key, HOUR, nx=True)
                await pipe.execute()
        return CodeCheck.INVALID

    def _digest(self, purpose: CodePurpose, email: str, code: str) -> str:
        return hmac.new(self._secret, f"{purpose}:{email}:{code}".encode(), sha256).hexdigest()
