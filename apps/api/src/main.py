import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.application.ports.auth import Mailer
from src.application.use_cases.auth import AuthUseCases
from src.config import Settings, get_settings
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL
from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.infrastructure.ai.gemini_evaluator import GeminiEvaluatorService
from src.infrastructure.cryptography.access_tokens import JwtAccessTokens
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.account_repository import SqlAccountRepository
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


def build_auth(settings: Settings) -> tuple[AuthUseCases | None, list[Closer]]:
    """Wire the auth use cases; None (routes answer 503) without a database, Redis or a mailer.

    Resend (D-07) is used whenever it is configured. Otherwise only outside prod the console mailer stands
    in; prod without Resend has no mailer, since the console one would log codes.
    """
    if not settings.database_url or not settings.redis_url:
        return None, []
    closers: list[Closer] = []
    mailer: Mailer
    if settings.resend_configured:
        resend = ResendMailer(settings.resend_api_key.get_secret_value(), settings.email_from)
        mailer = resend
        closers.append(resend.aclose)
    elif not settings.is_prod:
        mailer = ConsoleMailer()
    else:
        return None, []
    engine = create_engine(settings.database_url)
    redis = create_redis(settings.redis_url)
    # Outside prod a missing key gets a random one: codes and sessions then die with the process.
    secret = settings.secret_key.get_secret_value().encode() or secrets.token_bytes(32)
    auth = AuthUseCases(
        accounts=SqlAccountRepository(create_session_factory(engine)),
        hasher=BcryptPasswordHasher(),
        access_tokens=JwtAccessTokens(secret, ACCESS_TOKEN_TTL),
        refresh_tokens=RedisRefreshTokenStore(redis),
        codes=RedisCodeStore(redis, secret),
        attempts=RedisAttemptCounter(redis),
        mailer=mailer,
    )
    return auth, [*closers, redis.aclose, engine.dispose]


def create_app(settings: Settings | None = None, *, auth: AuthUseCases | None = None) -> FastAPI:
    settings = settings or get_settings()
    closers: list[Closer] = []
    if auth is None:
        auth, closers = build_auth(settings)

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
    # No Gemini key: the challenge routes answer 503 instead of calling with another key.
    gemini_key = settings.gemini_api_key.get_secret_value()
    app.state.challenge_generator = GeminiChallengeService(gemini_key) if gemini_key else None
    app.state.submission_evaluator = GeminiEvaluatorService(gemini_key) if gemini_key else None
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
