"""Alembic entry point. Run from apps/api: `alembic upgrade head`."""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.schema import SchemaItem

from src.config import get_settings
from src.infrastructure.database.migration_scope import PENDING_TABLES
from src.infrastructure.database.models import Base

target_metadata = Base.metadata

# Held for the whole run, inside its transaction: two runs at once (a retried deploy, a pre-deploy command per
# replica, a manual run) wait for each other, and the second finds the head already applied.
MIGRATION_LOCK_ID = 0x61747465_7374  # "attest", any constant shared by every run
# A migration waiting for a table lock fails after this instead of queueing every query behind it.
LOCK_TIMEOUT = "10s"


def include_object(  # tables in PENDING_TABLES (and their indexes, constraints) are left out
    obj: SchemaItem, name: str | None, type_: str, reflected: bool, compare_to: SchemaItem | None
) -> bool:
    if type_ == "table":
        return name not in PENDING_TABLES
    table = getattr(obj, "table", None)
    return getattr(table, "name", None) not in PENDING_TABLES


def _url() -> str:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        # Inside Alembic's own transaction: taken before any change, released by its commit or rollback.
        connection.exec_driver_sql(f"SELECT pg_advisory_xact_lock({MIGRATION_LOCK_ID})")
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(_url(), connect_args={"server_settings": {"lock_timeout": LOCK_TIMEOUT}})
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=_url(), target_metadata=target_metadata, literal_binds=True, include_object=include_object
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(_run_online())
