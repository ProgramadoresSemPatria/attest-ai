from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from src.domain.value_objects.identity_provider import IdentityProvider

CodePurpose = Literal["verify_email", "reset_password"]


class CodeCheck(StrEnum):
    OK = "ok"
    INVALID = "invalid"
    LOCKED = "locked"


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...

    async def verify(self, password: str, password_hash: str | None) -> bool:
        """With `password_hash=None`, spend the same time as a real check and return False."""
        ...


@dataclass(frozen=True, slots=True)
class AccessClaims:
    account_id: UUID
    session_started_at: datetime


class AccessTokens(Protocol):
    """Signed, short-lived tokens checked without Redis: an open session survives a Redis outage."""

    def issue(self, account_id: UUID, session_started_at: datetime) -> str: ...

    def read(self, token: str) -> AccessClaims | None:
        """None when the signature, type or expiry is wrong."""
        ...


@dataclass(frozen=True, slots=True)
class RefreshGrant:
    account_id: UUID
    session_started_at: datetime
    family: str


class RefreshTokenStore(Protocol):
    """Opaque refresh tokens, one family per login; each token works once (rotation)."""

    async def issue(self, account_id: UUID, session_started_at: datetime, family: str | None = None) -> str:
        """A new token; `family=None` starts a new login, otherwise it continues one."""
        ...

    async def consume(self, token: str) -> RefreshGrant | None:
        """Spend the token. Presenting an already spent token ends its whole family (theft)."""
        ...

    async def revoke(self, token: str) -> None: ...


class CodeStore(Protocol):
    async def issue(self, purpose: CodePurpose, email: str, ttl_seconds: int) -> str: ...

    async def check(self, purpose: CodePurpose, email: str, code: str, max_attempts: int) -> CodeCheck:
        """Consume the code when it matches; count a failed try otherwise."""
        ...


class AttemptCounter(Protocol):
    async def count(self, key: str) -> int: ...

    async def increment(self, key: str, window_seconds: int) -> int: ...

    async def reset(self, key: str) -> None: ...


class Mailer(Protocol):
    """Sending never raises: a lost e-mail is fixed by asking for a new code."""

    async def send_verification_code(self, to: str, code: str) -> None: ...

    async def send_reset_code(self, to: str, code: str) -> None: ...

    async def send_account_exists(self, to: str) -> None: ...


@dataclass(frozen=True, slots=True)
class ProviderIdentity:
    """Who the provider says logged in (BR-016).

    `subject` is the provider's id for the person, as text: Google's `sub`, GitHub's numeric user id.
    `verified_email` is None when the provider does not vouch for an e-mail: Google's `email_verified` is not
    true, or GitHub has no verified primary e-mail.
    """

    subject: str
    verified_email: str | None


class IdentityProviderClient(Protocol):
    """One provider's authorization code flow with PKCE (ADR 0007). It keeps no provider token."""

    def authorize_url(self, *, state: str, code_challenge: str, nonce: str) -> str: ...

    async def fetch_identity(self, *, code: str, code_verifier: str, nonce: str) -> ProviderIdentity:
        """Swap the code for the identity; AppError(PROVIDER_LOGIN_FAILED) when the provider fails."""
        ...


@dataclass(frozen=True, slots=True)
class OAuthAttempt:
    """A provider login between leaving for the provider and coming back (ADR 0007)."""

    provider: IdentityProvider
    state: str
    code_verifier: str
    nonce: str


class OAuthAttemptSealer(Protocol):
    """Puts the attempt in a signed, expiring cookie value, so the login needs no server-side store."""

    def seal(self, attempt: OAuthAttempt) -> str: ...

    def open(self, sealed: str) -> OAuthAttempt | None:
        """None when the signature, type or expiry is wrong."""
        ...
