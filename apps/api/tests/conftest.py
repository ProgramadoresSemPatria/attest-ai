"""Shared fixtures. The `.env` is never read in tests: it could point at real services."""

import logging
import os

os.environ["ENVIRONMENT"] = "test"

from src.config import Settings

Settings.model_config["env_file"] = None

from collections.abc import AsyncIterator  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import timedelta  # noqa: E402

import pytest  # noqa: E402
from fakeredis import FakeAsyncRedis, FakeServer  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.engine.interfaces import DBAPIConnection  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from src.application.use_cases.assessments import AssessmentUseCases  # noqa: E402
from src.application.use_cases.auth import AuthUseCases  # noqa: E402
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL  # noqa: E402
from src.infrastructure.cryptography.access_tokens import JwtAccessTokens  # noqa: E402
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher  # noqa: E402
from src.infrastructure.database.account_repository import SqlAccountRepository  # noqa: E402
from src.infrastructure.database.assessment_repository import SqlAssessmentRepository  # noqa: E402
from src.infrastructure.database.engine import create_session_factory  # noqa: E402
from src.infrastructure.database.models import Base  # noqa: E402
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter  # noqa: E402
from src.infrastructure.redis.code_store import RedisCodeStore  # noqa: E402
from src.infrastructure.redis.refresh_token_store import RedisRefreshTokenStore  # noqa: E402
from src.main import create_app  # noqa: E402

# aiosqlite (tests only; the API runs on asyncpg) traces every statement at DEBUG with its bound values: a
# certificate hash, a salt, a candidate name. Pinned at INFO, so a test or `--log-level=DEBUG` that lowers the
# root logger never records them and pytest never prints them in a failure report. Other loggers keep DEBUG.
logging.getLogger("aiosqlite").setLevel(logging.INFO)

FRONTEND_ORIGIN = "http://localhost:3000"
SECRET = b"test-only-secret-0123456789abcdef"


def make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": "test",
        "cookie_secure": False,
        "frontend_origins": FRONTEND_ORIGIN,
    }
    return Settings(_env_file=None, **{**base, **overrides})  # type: ignore[arg-type, call-arg]


@dataclass
class Outbox:
    """Fake mailer: records what would have been sent."""

    sent: list[tuple[str, str, str | None]] = field(default_factory=list)

    async def send_verification_code(self, to: str, code: str) -> None:
        self.sent.append(("verify", to, code))

    async def send_reset_code(self, to: str, code: str) -> None:
        self.sent.append(("reset", to, code))

    async def send_account_exists(self, to: str) -> None:
        self.sent.append(("exists", to, None))

    def last_code(self, kind: str, to: str) -> str:
        return next(code for k, t, code in reversed(self.sent) if k == kind and t == to and code)

    def kinds(self, to: str) -> list[str]:
        return [k for k, t, _ in self.sent if t == to]


def make_auth(
    accounts: SqlAccountRepository,
    redis: FakeAsyncRedis,
    outbox: Outbox,
    *,
    attempts: RedisAttemptCounter | None = None,
) -> AuthUseCases:
    return AuthUseCases(
        accounts=accounts,
        hasher=BcryptPasswordHasher(rounds=4),  # minimum cost: same algorithm, faster tests
        access_tokens=JwtAccessTokens(SECRET, ACCESS_TOKEN_TTL),
        refresh_tokens=RedisRefreshTokenStore(redis),
        codes=RedisCodeStore(redis, SECRET),
        attempts=attempts or RedisAttemptCounter(redis),
        mailer=outbox,
    )


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def redis_server() -> FakeServer:
    """Set `redis_server.connected = False` to take Redis down."""
    return FakeServer()


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """The app's SQLite database, tables created from the models, foreign keys enforced as PostgreSQL does."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)

    @event.listens_for(engine.sync_engine, "connect")
    def _foreign_keys(connection: DBAPIConnection, _: object) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app(db_engine: AsyncEngine, redis_server: FakeServer, outbox: Outbox) -> AsyncIterator[FastAPI]:
    """The API on SQLite and fakeredis. A test may set `app.state.assessments`
    (`tests.assessment_support.install_assessments`)."""
    engine = db_engine
    redis = FakeAsyncRedis(server=redis_server, decode_responses=True)
    attempts = RedisAttemptCounter(redis)
    auth = make_auth(
        SqlAccountRepository(create_session_factory(engine)),
        redis,
        outbox,
        attempts=attempts,
    )
    assessments = AssessmentUseCases(
        SqlAssessmentRepository(create_session_factory(engine)),
        wait=timedelta(days=30),
        other_tracks_wait=timedelta(days=7),
        challenge_minutes=60,
    )
    yield create_app(make_settings(), auth=auth, attempts=attempts, assessments=assessments)
    await redis.aclose()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http
