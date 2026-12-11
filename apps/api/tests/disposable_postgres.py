"""A PostgreSQL database created for one test and dropped after it: the only database tests write to.

`ATTEST_TEST_POSTGRES_URL` names a local server and a database to connect to for maintenance only (such as
`postgres`). Nothing in that database is read, written or dropped: each use creates a new database named
`attest_disposable_<32 hex digits>` on the server, checks it is empty, and drops that one database at the
end. A name this module did not generate is never dropped, and any check that fails stops the test
(fail closed): there is no fallback to the configured database.

The role needs the CREATEDB privilege. A local server only: the guard below refuses any other host.
"""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

DISPOSABLE_PREFIX: Final = "attest_disposable_"
_DISPOSABLE_NAME: Final = re.compile(DISPOSABLE_PREFIX + r"[0-9a-f]{32}")
_LOOPBACK: Final = frozenset({"127.0.0.1", "localhost", "::1"})
_DRIVER: Final = "postgresql+asyncpg"


class IsolationError(Exception):
    """A disposable database could not be set up or torn down safely: the test stops."""


def server_url(raw: str) -> URL:
    """The configured URL, checked: the asyncpg driver and a loopback host."""
    try:
        url = make_url(raw)
    except Exception:  # noqa: BLE001 (any parse failure stops the test; `from None` keeps the URL out)
        raise IsolationError("ATTEST_TEST_POSTGRES_URL is not a database URL") from None
    if url.drivername != _DRIVER:
        raise IsolationError(f"ATTEST_TEST_POSTGRES_URL must use {_DRIVER}")
    if url.host not in _LOOPBACK:
        raise IsolationError(
            "ATTEST_TEST_POSTGRES_URL must point at a local server (127.0.0.1, localhost, ::1)"
        )
    return url


def new_database_name() -> str:
    return DISPOSABLE_PREFIX + uuid4().hex


def is_disposable_name(name: object) -> bool:
    return type(name) is str and _DISPOSABLE_NAME.fullmatch(name) is not None


@asynccontextmanager
async def disposable_database(raw_url: str) -> AsyncIterator[URL]:
    """Create a new empty database, yield its URL, drop it. Only that database is ever dropped."""
    server = server_url(raw_url)
    name = new_database_name()
    admin = create_async_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        await _execute(admin, f'CREATE DATABASE "{_checked(name)}"')
        try:
            url = server.set(database=name)
            await _check_new_and_empty(url, name)
            yield url
        finally:
            await drop_disposable_database(admin, name)
    finally:
        await admin.dispose()


async def drop_disposable_database(admin: AsyncEngine, name: str) -> None:
    # FORCE ends connections a failed test left open, to this database only.
    await _execute(admin, f'DROP DATABASE IF EXISTS "{_checked(name)}" WITH (FORCE)')


def _checked(name: str) -> str:
    """The name, only if this module generated it: the only names that reach CREATE or DROP."""
    if not is_disposable_name(name):
        raise IsolationError("refusing a database this fixture did not create")
    return name


async def _check_new_and_empty(url: URL, name: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            current = await conn.scalar(text("SELECT current_database()"))
            tables = await conn.scalar(
                text(
                    "SELECT count(*) FROM pg_catalog.pg_tables "
                    "WHERE schemaname NOT IN ('pg_catalog', 'information_schema')"
                )
            )
    finally:
        await engine.dispose()
    if current != name:
        raise IsolationError("connected to another database than the one created")
    if tables != 0:
        raise IsolationError("the new database is not empty (does template1 hold tables?)")


async def _execute(engine: AsyncEngine, statement: str) -> None:
    async with engine.connect() as conn:
        await conn.execute(text(statement))
