from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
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

    # AI providers (ADR 0001): each is on when both its key and its model id are set. Prod needs at least one.
    # Model ids live here, never in code: providers retire models.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = ""

    # SQL executor (ADR 0002): one child process per execution, killed past the timeout.
    execution_timeout_seconds: float = Field(default=5.0, gt=0)
    execution_memory_mb: int = Field(default=256, gt=0)
    execution_max_rows: int = Field(default=1000, gt=0)
    execution_max_concurrent: int = Field(default=4, gt=0)

    # Assessment timing: challenge time and grace (BR-016), break and resume window (BR-006), and the wait
    # before a new assessment on the same track (BR-014, D-11; 0 in the demo).
    challenge_minutes: int = Field(default=60, gt=0)
    challenge_grace_seconds: int = Field(default=30, ge=0)
    break_seconds: int = Field(default=180, ge=0)
    resume_window_minutes: int = Field(default=30, gt=0)
    retake_wait_days: int = Field(default=30, ge=0)

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.get_secret_value() and self.gemini_model)

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key.get_secret_value() and self.groq_model)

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
    def _ai_providers_are_whole(self) -> Self:
        for name, key, model in (
            ("GEMINI", self.gemini_api_key, self.gemini_model),
            ("GROQ", self.groq_api_key, self.groq_model),
        ):
            if key.get_secret_value() and not model:
                raise ValueError(f"AI settings incomplete: {name}_MODEL is missing ({name}_API_KEY is set)")
            if model and not key.get_secret_value():
                raise ValueError(f"AI settings incomplete: {name}_API_KEY is missing ({name}_MODEL is set)")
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
        if not (self.gemini_configured or self.groq_configured):
            missing.append("GEMINI_API_KEY and GEMINI_MODEL, or GROQ_API_KEY and GROQ_MODEL")
        if missing:
            raise ValueError(f"prod settings missing: {', '.join(missing)}")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
