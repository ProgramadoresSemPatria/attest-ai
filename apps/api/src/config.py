from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The OpenAPI docs (/docs) are served only outside prod.
    environment: Literal["dev", "test", "prod"] = "prod"
    database_url: str = ""
    redis_url: str = ""
    secret_key: SecretStr = SecretStr("")
    frontend_origins: str = "http://localhost:3000"
    cookie_secure: bool = True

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
