from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # hide_input_in_errors: a boot error must not echo the input, which holds the secrets.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # The OpenAPI docs (/docs) are served only outside prod.
    environment: Literal["dev", "test", "prod"] = "prod"
    database_url: str = ""
    redis_url: str = ""
    secret_key: SecretStr = SecretStr("")
    frontend_origins: str = "http://localhost:3000"
    cookie_secure: bool = True
    # Resend (D-07): both or neither. Neither means console e-mails outside prod and auth off (503) in prod.
    resend_api_key: SecretStr = SecretStr("")
    email_from: str = ""
    # Gemini (ADR 0001). Empty means every Gemini call is refused: never another provider's key or a stand-in.
    gemini_api_key: SecretStr = SecretStr("")
    # The model id comes from config, not code: providers retire models (ADR 0001). Empty also refuses.
    gemini_model: str = ""
    # Groq (ADR 0001), same rules: a provider is on only with both its key and its model id.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = ""
    # AI circuit breaker and rate limit, per provider (ADR 0001). The per-minute budgets must stay below
    # each provider's free tier; the per-assessment cap counts both providers together.
    ai_circuit_failure_threshold: int = 3
    ai_circuit_cooldown_seconds: int = 60
    # Safety limit: an open circuit closes after this even if the probe never runs. Above the cool-down.
    ai_circuit_max_open_seconds: int = 900
    ai_probe_interval_seconds: int = 30
    ai_calls_per_assessment: int = 30
    gemini_calls_per_minute: int = 8
    groq_calls_per_minute: int = 25

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(o.strip() for o in self.frontend_origins.split(",") if o.strip())

    @property
    def access_cookie(self) -> str:
        return "__Host-attest_access" if self.cookie_secure else "attest_access"

    @property
    def refresh_cookie(self) -> str:
        # __Secure-, not __Host-: the refresh cookie is scoped to the auth routes, and __Host- needs path "/".
        return "__Secure-attest_refresh" if self.cookie_secure else "attest_refresh"

    @property
    def resend_configured(self) -> bool:
        return bool(self.resend_api_key.get_secret_value() and self.email_from)

    @model_validator(mode="after")
    def _email_is_both_or_neither(self) -> Self:
        # Any environment: half an e-mail setup would silently fall back to printing codes or to a 503.
        has_key = bool(self.resend_api_key.get_secret_value())
        if has_key and not self.email_from:
            raise ValueError("e-mail settings incomplete: EMAIL_FROM is missing (RESEND_API_KEY is set)")
        if self.email_from and not has_key:
            raise ValueError("e-mail settings incomplete: RESEND_API_KEY is missing (EMAIL_FROM is set)")
        return self

    @model_validator(mode="after")
    def _ai_limits_are_positive(self) -> Self:
        # Any environment: zero or a negative value would open every circuit or refuse every AI call.
        below_one = [
            name
            for name, value in (
                ("AI_CIRCUIT_FAILURE_THRESHOLD", self.ai_circuit_failure_threshold),
                ("AI_CIRCUIT_COOLDOWN_SECONDS", self.ai_circuit_cooldown_seconds),
                ("AI_CIRCUIT_MAX_OPEN_SECONDS", self.ai_circuit_max_open_seconds),
                ("AI_PROBE_INTERVAL_SECONDS", self.ai_probe_interval_seconds),
                ("AI_CALLS_PER_ASSESSMENT", self.ai_calls_per_assessment),
                ("GEMINI_CALLS_PER_MINUTE", self.gemini_calls_per_minute),
                ("GROQ_CALLS_PER_MINUTE", self.groq_calls_per_minute),
            )
            if value < 1
        ]
        if below_one:
            raise ValueError(f"AI limits must be 1 or more: {', '.join(below_one)}")
        return self

    @model_validator(mode="after")
    def _ai_max_open_outlasts_cooldown(self) -> Self:
        # Any environment: a safety limit within the cool-down would close every circuit before its trial.
        if self.ai_circuit_max_open_seconds <= self.ai_circuit_cooldown_seconds:
            raise ValueError(
                "AI limits inconsistent: AI_CIRCUIT_MAX_OPEN_SECONDS must be above "
                "AI_CIRCUIT_COOLDOWN_SECONDS"
            )
        return self

    @model_validator(mode="after")
    def _prod_is_complete(self) -> Self:
        # Fail at boot instead of running prod with no account store, no limits or a guessable key.
        if not self.is_prod:
            return self
        missing = [
            name
            for name, value in (
                ("DATABASE_URL", self.database_url),
                ("REDIS_URL", self.redis_url),
                ("FRONTEND_ORIGINS", self.frontend_origins),
            )
            if not value
        ]
        if len(self.secret_key.get_secret_value()) < 32:
            missing.append("SECRET_KEY (32+ characters)")
        if not self.cookie_secure:
            missing.append("COOKIE_SECURE=true")
        if missing:
            raise ValueError(f"prod settings missing: {', '.join(missing)}")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
