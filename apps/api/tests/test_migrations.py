"""The Alembic migrations against a real PostgreSQL (ADR 0006, ADR 0010).

Opt-in: needs `ATTEST_TEST_POSTGRES_URL` (each test creates its own disposable database and drops only that
one, `tests/disposable_postgres`); skipped without it, unless `ATTEST_TEST_MIGRATIONS_REQUIRED=1`, which CI's
migration job sets so that a missing database fails instead of skipping. Alembic runs as the deploy runs it:
its CLI in a child process, from a scratch directory (no `.env` is read), with only `DATABASE_URL` set.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.domain.entities.account import Account
from src.domain.value_objects.identity_provider import IdentityProvider
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.migration_scope import PENDING_TABLES
from src.infrastructure.database.models import Base
from tests.disposable_postgres import disposable_database

API_DIR = Path(__file__).resolve().parents[1]
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REQUIRED = os.environ.get("ATTEST_TEST_MIGRATIONS_REQUIRED") == "1"
HEAD = "0001"
MIGRATED_TABLES = {"accounts"}

if REQUIRED and not POSTGRES_URL:
    raise RuntimeError("ATTEST_TEST_MIGRATIONS_REQUIRED=1 but ATTEST_TEST_POSTGRES_URL is not set")

needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")


def _alembic_env(database_url: str) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "ENVIRONMENT": "test",
        "PYTHONPATH": str(API_DIR),
        "DATABASE_URL": database_url,
    }


def _alembic_argv(*args: str) -> list[str]:
    return [sys.executable, "-m", "alembic", "-c", str(API_DIR / "alembic.ini"), *args]


def alembic(database_url: str, scratch: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 (fixed argv: this interpreter's alembic and this repository's config)
        _alembic_argv(*args),
        cwd=scratch,
        env=_alembic_env(database_url),
        capture_output=True,
        check=False,
        text=True,
        timeout=120,
    )


def ok(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout + result.stderr


async def public_tables(database_url: str) -> set[str]:
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
            return {name for (name,) in rows}
    finally:
        await engine.dispose()


async def current_revision(database_url: str) -> str | None:
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        await engine.dispose()
    return version if isinstance(version, str) else None


def test_pending_tables_are_model_tables_no_migration_creates() -> None:
    # Runs without a database: the list names real tables only, and none the migrations already create.
    assert set(Base.metadata.tables) >= PENDING_TABLES
    assert not PENDING_TABLES & MIGRATED_TABLES
    assert set(Base.metadata.tables) == MIGRATED_TABLES | PENDING_TABLES


@needs_postgres
@pytest.mark.anyio
async def test_a_fresh_database_upgrades_to_head_and_matches_the_models(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        assert await public_tables(database_url) == MIGRATED_TABLES | {"alembic_version"}
        assert await current_revision(database_url) == HEAD
        assert "No new upgrade operations detected" in ok(alembic(database_url, tmp_path, "check"))


@needs_postgres
@pytest.mark.anyio
async def test_upgrading_a_migrated_database_changes_nothing_and_keeps_its_rows(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        try:
            repository = SqlAccountRepository(create_session_factory(engine))
            account = _account(password_hash="bcrypt-placeholder")
            assert await repository.add(account)
            ok(alembic(database_url, tmp_path, "upgrade", "head"))
            assert await current_revision(database_url) == HEAD
            assert await repository.get_by_id(account.id) == account
        finally:
            await engine.dispose()
        assert "No new upgrade operations detected" in ok(alembic(database_url, tmp_path, "check"))


@needs_postgres
@pytest.mark.anyio
async def test_two_upgrades_at_once_both_succeed_and_apply_the_head_once(tmp_path: Path) -> None:
    # A retried deploy or a pre-deploy command per replica: the advisory lock in env.py serializes them.
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        runs = [
            await asyncio.create_subprocess_exec(
                *_alembic_argv("upgrade", "head"),
                cwd=tmp_path,
                env=_alembic_env(database_url),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            for _ in range(2)
        ]
        outputs = await asyncio.wait_for(asyncio.gather(*(run.communicate() for run in runs)), timeout=120)
        for run, (output, _) in zip(runs, outputs, strict=True):
            assert run.returncode == 0, output.decode()
        assert await public_tables(database_url) == MIGRATED_TABLES | {"alembic_version"}
        assert await current_revision(database_url) == HEAD


@needs_postgres
@pytest.mark.anyio
async def test_the_migrated_accounts_table_keeps_the_auth_contracts(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        try:
            repository = SqlAccountRepository(create_session_factory(engine))
            password = _account(password_hash="bcrypt-placeholder")
            google = _account(google_sub="google-subject-1")
            github = _account(github_id=2**40)  # GitHub ids outgrow 32 bits: the column is BIGINT
            for account in (password, google, github):
                assert await repository.add(account), "each sign-in method alone is a valid account"
            assert await repository.get_by_provider(IdentityProvider.GOOGLE, "google-subject-1") == google
            assert await repository.get_by_provider(IdentityProvider.GITHUB, str(2**40)) == github

            # One account per e-mail, per Google subject and per GitHub id.
            assert not await repository.add(_account(email=password.email, password_hash="x"))
            assert not await repository.add(_account(google_sub="google-subject-1"))
            assert not await repository.add(_account(github_id=2**40))

            # Linking a provider may clear the password: the account still has a way to sign in.
            now = datetime.now(UTC)
            linked = await repository.link_provider(
                password.id,
                IdentityProvider.GOOGLE,
                "google-subject-2",
                verified_at=now,
                password_cleared_at=now,
            )
            assert linked
            stored = await repository.get_by_id(password.id)
            assert stored is not None
            assert stored.password_hash is None
            assert stored.google_sub == "google-subject-2"

            # No way to sign in at all is refused by the database, not only by the code.
            with pytest.raises(IntegrityError, match="ck_accounts_sign_in_method"):
                async with engine.begin() as conn:
                    await conn.execute(
                        text("INSERT INTO accounts (id, email, created_at) VALUES (:id, :email, now())"),
                        {"id": uuid.uuid4(), "email": "nobody@example.com"},
                    )
        finally:
            await engine.dispose()


@needs_postgres
@pytest.mark.anyio
async def test_downgrading_to_base_and_upgrading_again_round_trips(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        ok(alembic(database_url, tmp_path, "downgrade", "base"))
        assert await public_tables(database_url) == {"alembic_version"}
        assert await current_revision(database_url) is None
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        assert await public_tables(database_url) == MIGRATED_TABLES | {"alembic_version"}


@needs_postgres
def test_offline_sql_creates_only_the_migrated_tables(tmp_path: Path) -> None:
    # `--sql` never connects: the URL only picks the dialect.
    sql = ok(alembic(POSTGRES_URL, tmp_path, "upgrade", "head", "--sql"))
    assert "CREATE TABLE accounts" in sql
    for table in PENDING_TABLES:
        assert f"CREATE TABLE {table}" not in sql


def _account(
    *,
    email: str | None = None,
    password_hash: str | None = None,
    google_sub: str | None = None,
    github_id: int | None = None,
) -> Account:
    return Account(
        id=uuid.uuid4(),
        email=email or f"{uuid.uuid4().hex[:12]}@example.com",
        password_hash=password_hash,
        email_verified_at=datetime(2026, 12, 12, tzinfo=UTC),
        created_at=datetime(2026, 12, 12, tzinfo=UTC),
        google_sub=google_sub,
        github_id=github_id,
    )
