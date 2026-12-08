"""Redis connection settings and the fail-closed rule shared by every Redis store.

Every Redis failure becomes SERVICE_UNAVAILABLE: without the store there is no way to
check a refresh token, a code or a limit, so the request is refused (fail closed, BR-012).
Access tokens never come here, so an open session keeps working while Redis is down.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.domain.exceptions.errors import AppError, ErrorCode

# Seconds. Short, so a Redis outage answers 503 fast instead of hanging the request.
SOCKET_TIMEOUT = 2
CONNECT_TIMEOUT = 2

logger = logging.getLogger(__name__)


def create_redis(url: str) -> Redis:
    return Redis.from_url(
        url, decode_responses=True, socket_timeout=SOCKET_TIMEOUT, socket_connect_timeout=CONNECT_TIMEOUT
    )


@asynccontextmanager
async def fail_closed() -> AsyncIterator[None]:
    try:
        yield
    except RedisError as err:
        logger.warning("Redis unavailable: %s", type(err).__name__)
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from err
