import asyncio
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from src.application.blueprints.catalog import CATALOG
from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.ai import ModelsFor, TextModel
from src.application.ports.auth import AttemptCounter, IdentityProviderClient, Mailer
from src.application.ports.challenge import ChallengeGenerator
from src.application.ports.execution import CodeExecutor, SqlExecutor
from src.application.services.ai_circuit_probe import AiCircuitProbe
from src.application.services.ai_resilience import AiLimits, guarded_in_order
from src.application.services.certificate_issuance import CertificateIssuance
from src.application.services.challenge_fallback import BlueprintFallback
from src.application.services.part_tests import verify_challenge
from src.application.use_cases.account_certificates import ListAccountCertificates
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.application.use_cases.assessments import AssessmentUseCases
from src.application.use_cases.auth import AuthUseCases
from src.application.use_cases.candidate_name import CandidateNames
from src.application.use_cases.certificate_issue import IssueCertificate
from src.application.use_cases.certificate_verification import CertificateVerification
from src.application.use_cases.provider_login import ProviderLoginUseCases
from src.config import Settings, get_settings
from src.domain.policies.assessment_start import AVAILABLE_TRACKS, CODE_TRACKS
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL, OAUTH_ATTEMPT_TTL
from src.domain.value_objects.identity_provider import IdentityProvider
from src.domain.value_objects.track import Track
from src.infrastructure.ai import evaluation_schemas, gemini_challenge
from src.infrastructure.ai.gemini_challenge import GeminiChallengeService
from src.infrastructure.ai.gemini_client import PROVIDER as GEMINI
from src.infrastructure.ai.gemini_client import GeminiTextModel
from src.infrastructure.ai.groq_client import PROVIDER as GROQ
from src.infrastructure.ai.groq_client import GroqTextModel
from src.infrastructure.cryptography.access_tokens import JwtAccessTokens
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.cryptography.oauth_attempts import JwtOAuthAttemptSealer
from src.infrastructure.cryptography.passwords import BcryptPasswordHasher
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.assessment_repository import (
    SqlAssessmentRepository,
    SqlCertificateAssessmentReader,
)
from src.infrastructure.database.candidate_name_store import SqlCandidateNameStore
from src.infrastructure.database.certificate_repository import SqlCertificateRepository
from src.infrastructure.database.engine import create_engine, create_session_factory
from src.infrastructure.email.resend import ResendMailer
from src.infrastructure.email.senders import ConsoleMailer
from src.infrastructure.execution.code_executor import SandboxCodeExecutor
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from src.infrastructure.execution.railway_sandbox import RailwaySandbox
from src.infrastructure.identity.github import GitHubIdentityProvider
from src.infrastructure.identity.google import GoogleIdentityProvider
from src.infrastructure.jobs.runner import JobRunner
from src.infrastructure.redis.attempt_counter import RedisAttemptCounter
from src.infrastructure.redis.circuit_store import RedisCircuitStore
from src.infrastructure.redis.client import create_redis
from src.infrastructure.redis.code_store import RedisCodeStore
from src.infrastructure.redis.job_lock import RedisJobLock
from src.infrastructure.redis.refresh_token_store import RedisRefreshTokenStore
from src.presentation.api.errors import register_error_handlers
from src.presentation.api.v1.router import router as v1_router
from src.presentation.middleware.origin import origin_guard
from src.presentation.middleware.unhandled_errors import UnhandledErrors
from src.utils.time import utc_now

Closer = Callable[[], Awaitable[None]]


def build_auth(
    settings: Settings, engine: AsyncEngine | None
) -> tuple[AuthUseCases | None, ProviderLoginUseCases | None, AttemptCounter | None, list[Closer]]:
    """Wire the auth use cases and the attempt counter; None (routes answer 503) without a database, Redis or
    a mailer. The counter also holds the BR-010 usage limits.

    Resend (D-07) is used whenever it is configured. Otherwise only outside prod the console mailer stands
    in; prod without Resend has no mailer, since the console one would log codes. Google and GitHub login
    (BR-016) are each on only with their keys; without them e-mail and password login is unchanged.
    """
    if engine is None or not settings.redis_url:
        return None, None, None, []
    closers: list[Closer] = []
    mailer: Mailer
    if settings.resend_configured:
        resend = ResendMailer(settings.resend_api_key.get_secret_value(), settings.email_from)
        mailer = resend
        closers.append(resend.aclose)
    elif not settings.is_prod:
        mailer = ConsoleMailer()
    else:
        return None, None, None, []
    redis = create_redis(settings.redis_url)
    # Outside prod a missing key gets a random one: codes and sessions then die with the process.
    secret = settings.secret_key.get_secret_value().encode() or secrets.token_bytes(32)
    accounts = SqlAccountRepository(create_session_factory(engine))
    attempts = RedisAttemptCounter(redis)
    auth = AuthUseCases(
        accounts=accounts,
        hasher=BcryptPasswordHasher(),
        access_tokens=JwtAccessTokens(secret, ACCESS_TOKEN_TTL),
        refresh_tokens=RedisRefreshTokenStore(redis),
        codes=RedisCodeStore(redis, secret),
        attempts=attempts,
        mailer=mailer,
    )
    providers, provider_closers = build_identity_providers(settings)
    provider_login = ProviderLoginUseCases(
        accounts=accounts,
        providers=providers,
        attempts=JwtOAuthAttemptSealer(secret, OAUTH_ATTEMPT_TTL),
        open_session=auth.open_session,
    )
    return auth, provider_login, attempts, [*closers, *provider_closers, redis.aclose]


def build_identity_providers(
    settings: Settings,
) -> tuple[dict[IdentityProvider, IdentityProviderClient], list[Closer]]:
    providers: dict[IdentityProvider, IdentityProviderClient] = {}
    closers: list[Closer] = []
    if settings.google_configured:
        google = GoogleIdentityProvider(
            settings.google_client_id,
            settings.google_client_secret.get_secret_value(),
            settings.provider_redirect_uri(IdentityProvider.GOOGLE),
        )
        providers[IdentityProvider.GOOGLE] = google
        closers.append(google.aclose)
    if settings.github_configured:
        github = GitHubIdentityProvider(
            settings.github_client_id,
            settings.github_client_secret.get_secret_value(),
            settings.provider_redirect_uri(IdentityProvider.GITHUB),
        )
        providers[IdentityProvider.GITHUB] = github
        closers.append(github.aclose)
    return providers, closers


def build_certificate_verification(engine: AsyncEngine | None) -> CertificateVerification | None:
    """Wire public certificate verification; None (the route answers 503) without a database.

    Needs the database only: no Redis, no mailer, no login, so it stays up when auth is off.
    """
    if engine is None:
        return None
    hasher = Sha256CertificateHasher()
    return CertificateVerification(SqlCertificateRepository(create_session_factory(engine), hasher), hasher)


def build_account_certificates(engine: AsyncEngine | None) -> ListAccountCertificates | None:
    """Wire the logged-in candidate's certificate list; None (the route answers 503) without a database."""
    if engine is None:
        return None
    hasher = Sha256CertificateHasher()
    return ListAccountCertificates(SqlCertificateRepository(create_session_factory(engine), hasher), hasher)


def build_certificate_issue(engine: AsyncEngine | None) -> IssueCertificate | None:
    """Wire certificate issue (BR-008) on the stored assessments and names; None (503) without a database."""
    if engine is None:
        return None
    sessions = create_session_factory(engine)
    hasher = Sha256CertificateHasher()
    return IssueCertificate(
        SqlCertificateAssessmentReader(sessions),
        SqlCandidateNameStore(sessions),
        CertificateIssuance(SqlCertificateRepository(sessions, hasher), hasher, utc_now),
    )


def build_assessments(
    settings: Settings,
    engine: AsyncEngine | None,
    evaluation: AssessmentEvaluation | None,
) -> AssessmentUseCases | None:
    """Wire the assessment lifecycle; None (its routes answer 503) without a database. Without an AI
    provider (`evaluation` None) the interview asks prepared questions and grading waits (BR-018)."""
    if engine is None:
        return None
    return AssessmentUseCases(
        SqlAssessmentRepository(create_session_factory(engine)),
        wait=timedelta(days=settings.assessment_wait_days),
        other_tracks_wait=timedelta(days=settings.assessment_other_tracks_wait_days),
        challenge_minutes=settings.challenge_minutes,
        open_tracks=open_tracks(settings),
        evaluation=evaluation,
    )


def with_blueprints(
    settings: Settings,
    ai: ChallengeGenerator | None,
    sql_executor: SqlExecutor,
    code_executor: CodeExecutor | None,
) -> ChallengeGenerator:
    """The AI's generator, if any, with every challenge checked and Blueprints behind it (BR-002)."""

    async def verify(challenge: GeneratedChallenge) -> None:
        await verify_challenge(sql_executor, code_executor, challenge)

    return BlueprintFallback(ai, catalog=CATALOG, verify=verify, ai_seconds=settings.ai_challenge_seconds)


def open_tracks(settings: Settings) -> frozenset[Track]:
    """Full Stack and AI Engineer open only when asked to and with a sandbox to run their code (BR-001)."""
    if settings.code_tracks_open and settings.railway_sandbox_token.get_secret_value():
        return AVAILABLE_TRACKS | CODE_TRACKS
    return AVAILABLE_TRACKS


def ai_limits(settings: Settings, provider: str) -> AiLimits:
    """The ADR 0001 limits of one provider: the circuit numbers are shared, the per-minute budget is not."""
    calls_per_minute = {
        "gemini": settings.gemini_calls_per_minute,
        "groq": settings.groq_calls_per_minute,
    }
    if provider not in calls_per_minute:
        raise ValueError(f"unknown AI provider: {provider}")
    return AiLimits(
        failure_threshold=settings.ai_circuit_failure_threshold,
        cooldown_seconds=settings.ai_circuit_cooldown_seconds,
        max_open_seconds=settings.ai_circuit_max_open_seconds,
        calls_per_minute=calls_per_minute[provider],
        calls_per_assessment=settings.ai_calls_per_assessment,
    )


# Makes one provider's raw model: with a response schema (Gemini's format; Groq gets JSON mode) and a
# temperature for a service, with neither for the probe.
type RawModelFactory = Callable[[Mapping[str, object] | None, float | None], TextModel]


def ai_providers(settings: Settings) -> dict[str, RawModelFactory]:
    """The providers that are on, in the generation and grading order of ADR 0001: Gemini first, then Groq.

    A provider is on only with both its key and its model id: never another provider's key or a stand-in.
    """
    providers: dict[str, RawModelFactory] = {}
    gemini_key = settings.gemini_api_key.get_secret_value()
    if gemini_key and settings.gemini_model:
        gemini_model = settings.gemini_model

        def gemini(schema: Mapping[str, object] | None, temperature: float | None) -> TextModel:
            return GeminiTextModel(gemini_key, gemini_model, response_schema=schema, temperature=temperature)

        providers[GEMINI] = gemini
    groq_key = settings.groq_api_key.get_secret_value()
    if groq_key and settings.groq_model:
        groq_model = settings.groq_model

        def groq(schema: Mapping[str, object] | None, temperature: float | None) -> TextModel:
            return GroqTextModel(
                groq_key, groq_model, json_output=schema is not None, temperature=temperature
            )

        providers[GROQ] = groq
    return providers


def preference_order(providers: list[str], *, first: str) -> list[str]:
    """The ADR 0001 fallback order for one service: `first` leads when it is on, the others keep theirs."""
    return sorted(providers, key=lambda provider: provider != first)


def build_ai(
    settings: Settings,
) -> tuple[ChallengeGenerator | None, AssessmentEvaluation | None, JobRunner | None, list[Closer]]:
    """Wire the AI services behind the ADR 0001 guard, with fallback, and the probe of every provider.

    None (grading answers 503, a challenge comes from Blueprints) with no provider on, and without Redis: it
    holds the circuits and the budgets, so without it every call is refused (fail closed).
    """
    providers = ai_providers(settings)
    if not providers or not settings.redis_url:
        return None, None, None, []
    redis = create_redis(settings.redis_url)
    counter = RedisAttemptCounter(redis)
    circuit = RedisCircuitStore(redis)
    limits = {provider: ai_limits(settings, provider) for provider in providers}

    def models_for(schema: Mapping[str, object], temperature: float, *, first: str = GEMINI) -> ModelsFor:
        ordered = preference_order(list(providers), first=first)
        raw = {provider: providers[provider](schema, temperature) for provider in ordered}
        return guarded_in_order(raw, counter=counter, circuit=circuit, limits_by_provider=limits)

    generator = GeminiChallengeService(
        {
            track: models_for(schema, gemini_challenge.TEMPERATURE)
            for track, schema in gemini_challenge.RESPONSE_SCHEMAS.items()
        }
    )
    # ADR 0001: Groq asks the interview questions, Gemini grades; each falls back to the other.
    temperature = evaluation_schemas.TEMPERATURE
    evaluation = AssessmentEvaluation(
        questions=models_for(evaluation_schemas.QUESTION_RESPONSE_SCHEMA, temperature, first=GROQ),
        grading=models_for(evaluation_schemas.GRADING_RESPONSE_SCHEMA, temperature),
        feedback=models_for(evaluation_schemas.FEEDBACK_RESPONSE_SCHEMA, temperature),
    )
    # The probe calls the raw models, not the guard, which refuses every call while a circuit is open.
    probe = AiCircuitProbe(
        models={provider: make(None, None) for provider, make in providers.items()},
        circuit=circuit,
        counter=counter,
        limits_by_provider=limits,
    )
    runner = JobRunner(RedisJobLock(redis))
    runner.add("ai_circuit_probe", settings.ai_probe_interval_seconds, probe.run)
    return generator, evaluation, runner, [redis.aclose]


def create_app(
    settings: Settings | None = None,
    *,
    auth: AuthUseCases | None = None,
    provider_login: ProviderLoginUseCases | None = None,
    attempts: AttemptCounter | None = None,
    certificate_verification: CertificateVerification | None = None,
    certificate_issue: IssueCertificate | None = None,
    candidate_names: CandidateNames | None = None,
    assessments: AssessmentUseCases | None = None,
    account_certificates: ListAccountCertificates | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    closers: list[Closer] = []
    # One engine, so one connection pool, for every use case wired here; created only if one needs it.
    engine: AsyncEngine | None = None
    if settings.database_url and None in (
        auth,
        certificate_verification,
        certificate_issue,
        candidate_names,
        assessments,
        account_certificates,
    ):
        engine = create_engine(settings.database_url)
    if auth is None:
        auth, built_provider_login, built_attempts, closers = build_auth(settings, engine)
        if provider_login is None:
            provider_login = built_provider_login
        if attempts is None:
            attempts = built_attempts
    sql_executor = DuckDbExecutor(
        timeout_seconds=settings.execution_timeout_seconds,
        memory_mb=settings.execution_memory_mb,
        max_rows=settings.execution_max_rows,
        max_concurrent=settings.execution_max_concurrent,
    )
    sandbox: RailwaySandbox | None = None
    code_executor: SandboxCodeExecutor | None = None
    if settings.railway_sandbox_token.get_secret_value():
        sandbox = RailwaySandbox(settings.railway_sandbox_token)
        code_executor = SandboxCodeExecutor(sandbox)
    if certificate_verification is None:
        certificate_verification = build_certificate_verification(engine)
    if certificate_issue is None:
        certificate_issue = build_certificate_issue(engine)
    if candidate_names is None and engine is not None:
        candidate_names = CandidateNames(SqlCandidateNameStore(create_session_factory(engine)))
    if account_certificates is None:
        account_certificates = build_account_certificates(engine)
    ai_generator, evaluation, runner, ai_closers = build_ai(settings)
    closers.extend(ai_closers)
    if assessments is None:
        assessments = build_assessments(settings, engine, evaluation)
    if engine is not None:
        closers.append(engine.dispose)
    if sandbox is not None:
        closers.append(sandbox.aclose)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        warm = asyncio.create_task(sandbox.warm()) if sandbox is not None else None
        if runner is not None:
            await runner.start()
        yield
        if warm is not None and not warm.done():
            warm.cancel()
            with suppress(asyncio.CancelledError):
                await warm
        if runner is not None:
            # Before the closers: a running job must not use a closed Redis client.
            await runner.stop()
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
    app.state.provider_login = provider_login
    app.state.certificate_verification = certificate_verification
    app.state.assessments = assessments
    app.state.attempts = attempts  # None without Redis: the BR-010 limit then refuses (fail closed)
    app.state.challenge_generator = with_blueprints(settings, ai_generator, sql_executor, code_executor)
    app.state.certificate_issue = certificate_issue  # None without a database: the issue route answers 503
    app.state.candidate_names = candidate_names  # None without a database: the name routes answer 503
    app.state.account_certificates = account_certificates  # likewise: the list answers 503, never empty
    app.state.sql_executor = sql_executor
    app.state.code_executor = code_executor  # None without a token: Python and TypeScript parts cannot run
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
