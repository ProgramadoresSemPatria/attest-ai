import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.ports.auth import AttemptCounter, Mailer
from src.application.use_cases.auth import AuthUseCases
from src.application.use_cases.certificate_verification import CertificateVerification
from src.config import Settings, get_settings
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL
from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.infrastructure.ai.gemini_client import GeminiClient
from src.infrastructure.ai.gemini_evaluator import GeminiEvaluatorService
from src.infrastructure.cryptography.access_tokens import JwtAccessTokens
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.email.resend import ResendMailer
from src.infrastructure.email.senders import ConsoleMailer
from src.infrastructure.execution.sandbox import SandboxService
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.infrastructure.redis.client import create_redis
from src.infrastructure.redis.code_store import RedisCodeStore
from src.infrastructure.redis.refresh_token_store import RedisRefreshTokenStore
from src.presentation.api.errors import register_error_handlers
from src.presentation.api.v1.router import router as v1_router
from src.presentation.middleware.origin import origin_guard
from src.presentation.middleware.unhandled_errors import UnhandledErrors

Closer = Callable[[], Awaitable[None]]


def build_auth(
    settings: Settings, engine: AsyncEngine | None
) -> tuple[AuthUseCases | None, AttemptCounter | None, list[Closer]]:
    """Wire the auth use cases and the attempt counter; None (routes answer 503) without a database, Redis or
    a mailer. The counter also holds the BR-010 usage limits.

    Resend (D-07) is used whenever it is configured. Otherwise only outside prod the console mailer stands
    in; prod without Resend has no mailer, since the console one would log codes.
    """
    if engine is None or not settings.redis_url:
        return None, None, []
    closers: list[Closer] = []
    mailer: Mailer
    if settings.resend_configured:
        resend = ResendMailer(settings.resend_api_key.get_secret_value(), settings.email_from)
        mailer = resend
        closers.append(resend.aclose)
    elif not settings.is_prod:
        mailer = ConsoleMailer()
    else:
        return None, None, []
    redis = create_redis(settings.redis_url)
    # Outside prod a missing key gets a random one: codes and sessions then die with the process.
    secret = settings.secret_key.get_secret_value().encode() or secrets.token_bytes(32)
    attempts = RedisAttemptCounter(redis)
    auth = AuthUseCases(
        accounts=SqlAccountRepository(create_session_factory(engine)),
        hasher=BcryptPasswordHasher(),
        access_tokens=JwtAccessTokens(secret, ACCESS_TOKEN_TTL),
        refresh_tokens=RedisRefreshTokenStore(redis),
        codes=RedisCodeStore(redis, secret),
        attempts=attempts,
        mailer=mailer,
    )
    return auth, attempts, [*closers, redis.aclose]


def build_certificate_verification(engine: AsyncEngine | None) -> CertificateVerification | None:
    """Wire public certificate verification; None (the route answers 503) without a database.

    Needs the database only: no Redis, no mailer, no login, so it stays up when auth is off.
    """
    if engine is None:
        return None
    hasher = Sha256CertificateHasher()
    return CertificateVerification(SqlCertificateRepository(create_session_factory(engine), hasher), hasher)


def create_app(
    settings: Settings | None = None,
    *,
    auth: AuthUseCases | None = None,
    attempts: AttemptCounter | None = None,
    certificate_verification: CertificateVerification | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    closers: list[Closer] = []
    # One engine, so one connection pool, for every use case wired here; created only if one needs it.
    engine: AsyncEngine | None = None
    if settings.database_url and (auth is None or certificate_verification is None):
        engine = create_engine(settings.database_url)
    if auth is None:
        auth, attempts, closers = build_auth(settings, engine)
    if certificate_verification is None:
        certificate_verification = build_certificate_verification(engine)
    if engine is not None:
        closers.append(engine.dispose)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        for close in closers:
            await close()

    docs = not settings.is_prod
    app = FastAPI(
        title="attest.ai API",
        version="0.1.0",
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.auth = auth
    app.state.certificate_verification = certificate_verification
    app.state.attempts = attempts  # None without Redis: the BR-010 limit then refuses (fail closed)
    # No Gemini key or model id: the challenge routes answer 503 instead of calling with another key.
    gemini_key = settings.gemini_api_key.get_secret_value()
    gemini = GeminiClient(gemini_key, settings.gemini_model) if gemini_key and settings.gemini_model else None
    app.state.challenge_generator = GeminiChallengeService(gemini) if gemini else None
    app.state.submission_evaluator = GeminiEvaluatorService(gemini) if gemini else None
    app.state.sql_runner = SandboxService()
    register_error_handlers(app)
    app.middleware("http")(origin_guard(settings.allowed_origins))
    # Added last, so it wraps every other middleware: no exception reaches the server's own logging.
    app.add_middleware(UnhandledErrors)
    app.include_router(v1_router)

    @app.get("/health", tags=["health"], summary="Liveness")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
