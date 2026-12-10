"""PostgreSQL connection settings: the pool and the timeouts live here, not in the wiring."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

POOL_SIZE = 5
MAX_OVERFLOW = 10
# Seconds. A slow database fails the request instead of holding it open.
POOL_TIMEOUT = 5
CONNECT_TIMEOUT = 5
COMMAND_TIMEOUT = 10


def create_engine(url: str) -> AsyncEngine:
    """`url` must use the asyncpg driver (`postgresql+asyncpg://`): the timeouts are asyncpg options."""
    return create_async_engine(
        url,
        pool_pre_ping=True,
        # Bound values (e-mails, password hashes, candidate names, certificate salts) stay out of the text
        # SQLAlchemy writes for an error. It does not reach the driver's own error, chained under it, whose
        # DETAIL can quote the failing row: `presentation.middleware.unhandled_errors` logs no such message.
        hide_parameters=True,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_timeout=POOL_TIMEOUT,
        connect_args={"timeout": CONNECT_TIMEOUT, "command_timeout": COMMAND_TIMEOUT},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
