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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.dto.assessment import PartSubmission, QuestionSource, StoredTurn, Submission
from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.certificate_repository import CertificateStored
from src.domain.entities.account import Account
from src.domain.entities.certificate import StoredCertificate
from src.domain.entities.report import Report
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.identity_provider import IdentityProvider
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.database.models import Base
from src.main import create_app
from tests.conftest import make_settings
from tests.disposable_postgres import disposable_database
from tests.test_certificate_hash import V1_DIGEST, V1_RECORD, V1_SALT
from tests.test_challenge_generation import PART

API_DIR = Path(__file__).resolve().parents[1]
POSTGRES_URL = os.environ.get("ATTEST_TEST_POSTGRES_URL", "")
REQUIRED = os.environ.get("ATTEST_TEST_MIGRATIONS_REQUIRED") == "1"
HEAD = "0004"
MIGRATED_TABLES = {"accounts", "assessments", "certificates", "interview_turns"}

if REQUIRED and not POSTGRES_URL:
    raise RuntimeError("ATTEST_TEST_MIGRATIONS_REQUIRED=1 but ATTEST_TEST_POSTGRES_URL is not set")

needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="ATTEST_TEST_POSTGRES_URL is not set")


def _alembic_env(database_url: str) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        # Windows only: without it the child cannot open a socket (WinError 10106).
        **({"SYSTEMROOT": os.environ["SYSTEMROOT"]} if "SYSTEMROOT" in os.environ else {}),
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


async def columns(database_url: str, table: str) -> set[str]:
    engine = create_engine(database_url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = :table"),
                {"table": table},
            )
            return {row[0] for row in rows}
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


def test_every_model_table_has_a_migration() -> None:
    # Runs without a database. `alembic check` compares the whole metadata, with no table left out: a model
    # added without its migration fails there, and this names the table list the migrations must create.
    assert set(Base.metadata.tables) == MIGRATED_TABLES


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
async def test_the_public_certificate_route_answers_from_a_database_built_by_the_migrations(
    tmp_path: Path,
) -> None:
    # The real app, wired from settings alone (no injected use case), on tables only Alembic created.
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        try:
            repository = SqlCertificateRepository(create_session_factory(engine), Sha256CertificateHasher())
            await _start_assessment(engine, V1_RECORD.assessment_id)
            stored = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)
            assert isinstance(await repository.add_once(stored), CertificateStored)
        finally:
            await engine.dispose()

        route = "/api/v1/certificate/{}"
        with TestClient(create_app(make_settings(database_url=database_url))) as client:
            valid = client.get(route.format(V1_DIGEST))
            assert valid.status_code == 200
            assert valid.content == (
                b'{"status":"valid","certificate":{"candidateName":"Maria Silva","track":"data_engineer",'
                b'"issuedAt":"2026-12-12T14:03:07Z","technicalScore":87,"reasoningScore":74,'
                b'"independenceScore":91}}'
            )
            unknown = client.get(route.format("0" * 64))
            assert unknown.status_code == 404
            assert unknown.json() == {"error": {"code": "NOT_FOUND", "message": "Not found."}}

            engine = create_engine(database_url)
            try:
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE certificates SET technical_score = 100"))
            finally:
                await engine.dispose()
            tampered = client.get(route.format(V1_DIGEST))
            assert tampered.status_code == 200
            assert tampered.json() == {"status": "invalid"}


@needs_postgres
@pytest.mark.anyio
async def test_the_migrated_certificates_table_refuses_out_of_range_rows(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        insert = text(
            "INSERT INTO certificates (certificate_hash, assessment_id, format, candidate_name, track,"
            " technical_score, reasoning_score, independence_score, issued_at, salt)"
            " VALUES (:hash, :assessment, 'attest.ai/certificate/v1', 'Name', 'data_engineer', :score,"
            " 50, 50, now(), :salt)"
        )
        row = {"hash": "a" * 64, "assessment": uuid.uuid4(), "score": 50, "salt": bytes(32)}
        try:
            with pytest.raises(IntegrityError, match="fk_certificates_assessment_id"):
                async with engine.begin() as conn:
                    await conn.execute(insert, row)
            await _start_assessment(engine, row["assessment"])
            for bad, constraint in (
                ({"hash": "a" * 63}, "ck_certificates_hash_length"),
                ({"salt": bytes(31)}, "ck_certificates_salt_length"),
                ({"score": 101}, "ck_certificates_technical_score"),
            ):
                with pytest.raises(IntegrityError, match=constraint):
                    async with engine.begin() as conn:
                        await conn.execute(insert, {**row, **bad})
            async with engine.begin() as conn:
                await conn.execute(insert, row)
            # One certificate per assessment.
            with pytest.raises(IntegrityError, match="uq_certificates_assessment_id"):
                async with engine.begin() as conn:
                    await conn.execute(insert, {**row, "hash": "b" * 64})
        finally:
            await engine.dispose()


@needs_postgres
@pytest.mark.anyio
async def test_br014_the_migrated_assessments_table_allows_one_in_progress_per_account(
    tmp_path: Path,
) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        try:
            repository = SqlAssessmentRepository(create_session_factory(engine))
            account, other = _account(password_hash="x"), _account(password_hash="x")
            for owner in (account, other):
                assert await SqlAccountRepository(create_session_factory(engine)).add(owner)
            now = datetime.now(UTC)

            # Five starts at the same moment, each on its own connection: the database lets one through.
            ids = [uuid.uuid4() for _ in range(5)]
            reserved = await asyncio.gather(
                *(repository.reserve(each, account.id, Track.DATA_ENGINEER, now) for each in ids)
            )
            assert sorted(reserved) == [False, False, False, False, True]
            assert await repository.reserve(uuid.uuid4(), other.id, Track.DATA_ENGINEER, now)

            winner = ids[reserved.index(True)]
            assert await repository.abandon(winner, account.id, now)
            current = uuid.uuid4()
            assert await repository.reserve(current, account.id, Track.DATA_ENGINEER, now)

            # The challenge comes back unchanged, a NUL character included; its time then ends it (BR-017).
            challenge = GeneratedChallenge(Track.DATA_ENGINEER, 12345, "Orders\x00per day", (PART, PART))
            assert await repository.show_challenge(current, challenge, now)
            stored = await repository.get_owned(current, account.id)
            assert stored is not None
            assert stored.challenge == challenge
            later = now + timedelta(seconds=1)
            await repository.close_stale(account.id, generating_before=later, overdue_before=later)
            stored = await repository.get_owned(current, account.id)
            assert stored is not None
            assert (stored.status, stored.ended_at) == (AssessmentStatus.NOT_PASSED, now)

            # An end date without a finished status, or the reverse, would break the waiting period.
            for broken in (
                text("UPDATE assessments SET ended_at = NULL WHERE id = :id"),
                text("UPDATE assessments SET status = 'in_progress' WHERE id = :id"),
            ):
                with pytest.raises(IntegrityError, match="ck_assessments_ended_at"):
                    async with engine.begin() as conn:
                        await conn.execute(broken, {"id": winner})
        finally:
            await engine.dispose()


@needs_postgres
@pytest.mark.anyio
async def test_downgrading_step_by_step_removes_each_change(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        ok(alembic(database_url, tmp_path, "downgrade", "0003"))
        assert await public_tables(database_url) == {
            "accounts",
            "assessments",
            "certificates",
            "alembic_version",
        }
        assert "name" not in await columns(database_url, "accounts")
        assert "graded_at" not in await columns(database_url, "assessments")
        ok(alembic(database_url, tmp_path, "downgrade", "0002"))
        assert await public_tables(database_url) == {"accounts", "certificates", "alembic_version"}
        assert await current_revision(database_url) == "0002"
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        assert await current_revision(database_url) == HEAD


@needs_postgres
@pytest.mark.anyio
async def test_0004_keeps_existing_rows_and_its_checks_hold_the_step_order(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "0003"))
        engine = create_engine(database_url)
        try:
            account = _account(password_hash="x")
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO accounts (id, email, password_hash, email_verified_at, created_at)"
                        " VALUES (:id, :email, 'x', now(), now())"
                    ),
                    {"id": account.id, "email": account.email},
                )
                await conn.execute(
                    text(
                        "INSERT INTO assessments (id, account_id, track, status, started_at)"
                        " VALUES (:id, :account, 'data_engineer', 'generating', now())"
                    ),
                    {"id": uuid.uuid4(), "account": account.id},
                )
            ok(alembic(database_url, tmp_path, "upgrade", "head"))
            async with engine.connect() as conn:
                kept = (await conn.execute(text("SELECT count(*) FROM assessments"))).scalar_one()
                name = (await conn.execute(text("SELECT name FROM accounts"))).scalar_one()
            assert (kept, name) == (1, None)

            for broken, constraint in (
                (
                    "UPDATE assessments SET status = 'passed', ended_at = now()",
                    "ck_assessments_passed_graded",
                ),
                (
                    (
                        "UPDATE assessments SET status = 'pending', interview_ended_at = now(),"
                        " submitted_at = now(), submission = '{}', graded_at = now(), final_score = 1"
                    ),
                    "ck_assessments_pending_ungraded",
                ),
                ("UPDATE assessments SET final_score = 101, graded_at = now()", "ck_assessments_final_score"),
                ("UPDATE assessments SET step_lease = gen_random_uuid()", "ck_assessments_step_lease"),
            ):
                with pytest.raises(IntegrityError, match=constraint):
                    async with engine.begin() as conn:
                        await conn.execute(text(broken))
        finally:
            await engine.dispose()


@needs_postgres
@pytest.mark.anyio
async def test_concurrent_steps_take_the_lease_once_and_grade_once(tmp_path: Path) -> None:
    async with disposable_database(POSTGRES_URL) as url:
        database_url = url.render_as_string(hide_password=False)
        ok(alembic(database_url, tmp_path, "upgrade", "head"))
        engine = create_engine(database_url)
        try:
            sessions = create_session_factory(engine)
            repository = SqlAssessmentRepository(sessions)
            account = _account(password_hash="x")
            assert await SqlAccountRepository(sessions).add(account)
            now = datetime.now(UTC)
            assessment = uuid.uuid4()
            assert await repository.reserve(assessment, account.id, Track.DATA_ENGINEER, now)
            challenge = GeneratedChallenge(Track.DATA_ENGINEER, 1, "Orders", (PART, PART))
            assert await repository.show_challenge(assessment, challenge, now + timedelta(hours=1))

            # Five requests at once, each on its own connection: one takes the lease.
            leases = [uuid.uuid4() for _ in range(5)]
            taken = await asyncio.gather(
                *(
                    repository.acquire_step(assessment, lease, now, now + timedelta(seconds=90))
                    for lease in leases
                )
            )
            assert sorted(taken) == [False, False, False, False, True]
            await repository.release_step(assessment, leases[taken.index(True)])

            submission = Submission(
                parts=tuple(
                    PartSubmission(
                        code="SELECT 1",
                        answered=True,
                        visible_pass=True,
                        visible_error=None,
                        hidden_passed=1,
                        hidden_total=1,
                    )
                    for _ in range(2)
                ),
                telemetry=None,
                executions=0,
                submitted_at=now,
            )
            assert await repository.record_submission(assessment, submission, ended_at=None)
            turn = StoredTurn(
                position=1,
                question="Why?",
                source=QuestionSource.PREPARED,
                part=1,
                citation=None,
                answer=None,
            )
            assert await repository.add_turn(assessment, turn, now)
            assert not await repository.add_turn(assessment, turn, now)  # one question per position
            assert await repository.record_answer(assessment, 1, "Because.", now)
            assert await repository.end_interview(assessment, now)

            report = Report(technical=100, reasoning=80, independence=80, final=86, passed=True)
            graded = await asyncio.gather(
                *(repository.record_grade(assessment, report, now) for _ in range(5))
            )
            assert sorted(graded) == [False, False, False, False, True]
            stored = await repository.get_owned(assessment, account.id)
            assert stored is not None
            assert (stored.status, stored.report, stored.ended_at) == (AssessmentStatus.PASSED, report, now)
            assert stored.turns[0].citation is None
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
def test_offline_sql_creates_the_migrated_tables(tmp_path: Path) -> None:
    # `--sql` never connects: the URL only picks the dialect.
    sql = ok(alembic(POSTGRES_URL, tmp_path, "upgrade", "head", "--sql"))
    for table in MIGRATED_TABLES:
        assert f"CREATE TABLE {table}" in sql
    assert "FOREIGN KEY(assessment_id) REFERENCES assessments (id)" in sql


async def _start_assessment(engine: AsyncEngine, assessment_id: uuid.UUID) -> None:
    """A stored assessment of a new account, for a certificate to name."""
    sessions = create_session_factory(engine)
    account = _account(password_hash="bcrypt-placeholder")
    assert await SqlAccountRepository(sessions).add(account)
    now = datetime.now(UTC)
    assert await SqlAssessmentRepository(sessions).reserve(
        assessment_id, account.id, Track.DATA_ENGINEER, now
    )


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
