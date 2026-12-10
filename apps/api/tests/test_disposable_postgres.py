"""The PostgreSQL test fixture never targets a database it did not create (audit finding H1).

The old guard accepted any local database whose name contained "test", and `attest`, the development
database in `.env.example`, does. These tests run without PostgreSQL: a recording engine stands in for the
server and keeps every statement the fixture sends. The last one runs against a real server when
`ATTEST_TEST_POSTGRES_URL` is set.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests import disposable_postgres
from tests.disposable_postgres import (
    DISPOSABLE_PREFIX,
    IsolationError,
    disposable_database,
    drop_disposable_database,
    is_disposable_name,
    new_database_name,
    server_url,
)

pytestmark = pytest.mark.anyio

# The development database URL from `.env.example`, with placeholder credentials.
DEVELOPMENT_URL = "postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/attest"
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")


class _Engine: ...


class _Connection: ...


class _Server:
    """What a fake server was sent, and what it answers to the fixture's two checks."""

    def __init__(self, *, tables: int = 0, wrong_database: bool = False) -> None:
        self.statements: list[tuple[str | None, str]] = []
        self.tables = tables
        self.wrong_database = wrong_database

    def engine(self, url: URL | str, **_: Any) -> _Engine:
        return _Engine(self, make_url(url).database)


class _Engine:
    def __init__(self, server: _Server, database: str | None) -> None:
        self.server = server
        self.database = database

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[_Connection]:
        yield _Connection(self)

    async def dispose(self) -> None:
        return None


class _Connection:
    def __init__(self, engine: _Engine) -> None:
        self.engine = engine

    async def execute(self, statement: Any) -> None:
        self.engine.server.statements.append((self.engine.database, str(statement)))

    async def scalar(self, statement: Any) -> object:
        sql = str(statement)
        self.engine.server.statements.append((self.engine.database, sql))
        if "current_database" in sql:
            return "attest" if self.engine.server.wrong_database else self.engine.database
        return self.engine.server.tables


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> _Server:
    fake = _Server()
    monkeypatch.setattr(disposable_postgres, "create_async_engine", fake.engine)
    return fake


def _writes(server: _Server) -> list[str]:
    return [sql for _, sql in server.statements if sql.startswith(("CREATE", "DROP"))]


async def test_development_database_url_creates_and_drops_only_a_new_database(server: _Server) -> None:
    async with disposable_database(DEVELOPMENT_URL) as url:
        name = url.database
        assert is_disposable_name(name)
        assert name != "attest"
        assert (url.host, url.port, url.username) == ("127.0.0.1", 5432, "USER")
    assert _writes(server) == [f'CREATE DATABASE "{name}"', f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)']
    # The configured database is only connected to, for CREATE and DROP: nothing else is sent there.
    assert [sql for database, sql in server.statements if database == "attest"] == _writes(server)


async def test_a_failing_test_still_drops_its_database_and_only_it(server: _Server) -> None:
    with pytest.raises(RuntimeError):
        async with disposable_database(DEVELOPMENT_URL) as url:
            raise RuntimeError("the test failed")
    assert _writes(server)[-1] == f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'


@pytest.mark.parametrize(
    ("answers", "reason"),
    [
        pytest.param({"tables": 2}, "not empty", id="new-database-has-tables"),
        pytest.param({"wrong_database": True}, "another database", id="connected-elsewhere"),
    ],
)
async def test_isolation_that_cannot_be_established_stops_the_test(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any], reason: str
) -> None:
    fake = _Server(**answers)
    monkeypatch.setattr(disposable_postgres, "create_async_engine", fake.engine)
    with pytest.raises(IsolationError, match=reason):
        async with disposable_database(DEVELOPMENT_URL):
            pytest.fail("the test must not run")
    created = _writes(fake)[0].split('"')[1]
    assert _writes(fake) == [
        f'CREATE DATABASE "{created}"',
        f'DROP DATABASE IF EXISTS "{created}" WITH (FORCE)',
    ]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("postgresql+asyncpg://u:p@db.example.com:5432/attest_test", id="remote-host"),
        pytest.param("postgresql+asyncpg://u:p@10.0.0.5/attest_test", id="private-address"),
        pytest.param("postgresql+asyncpg://u:p@/attest_test", id="no-host"),
        pytest.param("postgresql+psycopg://u:p@127.0.0.1/attest_test", id="other-driver"),
        pytest.param("not a url", id="not-a-url"),
    ],
)
async def test_non_local_or_unexpected_url_is_refused_before_any_connection(
    server: _Server, url: str
) -> None:
    with pytest.raises(IsolationError):
        async with disposable_database(url):
            pytest.fail("the test must not run")
    assert server.statements == []


@pytest.mark.parametrize(
    "name",
    [
        "attest",
        "attest_test",
        "postgres",
        "template1",
        DISPOSABLE_PREFIX,
        DISPOSABLE_PREFIX + "0" * 31,
        DISPOSABLE_PREFIX + "A" * 32,
        DISPOSABLE_PREFIX + "0" * 32 + '"; DROP DATABASE attest; --',
        DISPOSABLE_PREFIX + "0" * 32 + chr(10),
    ],
)
async def test_drop_refuses_a_database_the_fixture_did_not_create(server: _Server, name: str) -> None:
    with pytest.raises(IsolationError):
        await drop_disposable_database(server.engine(DEVELOPMENT_URL), name)  # type: ignore[arg-type]
    assert server.statements == []


def test_generated_names_are_new_and_disposable() -> None:
    names = {new_database_name() for _ in range(100)}
    assert len(names) == 100
    assert all(is_disposable_name(name) for name in names)
    assert server_url(DEVELOPMENT_URL).database == "attest"  # accepted as a server, never as the target


@pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")
async def test_postgres_disposable_database_is_gone_afterwards() -> None:
    admin = create_async_engine(server_url(POSTGRES_URL), poolclass=NullPool)
    try:
        async with disposable_database(POSTGRES_URL) as url:
            name = url.database
            async with admin.connect() as conn:
                exists = await conn.scalar(
                    text("SELECT count(*) FROM pg_database WHERE datname = :name"), {"name": name}
                )
            assert exists == 1
        async with admin.connect() as conn:
            left = await conn.scalar(
                text("SELECT count(*) FROM pg_database WHERE datname = :name"), {"name": name}
            )
        assert left == 0
    finally:
        await admin.dispose()
