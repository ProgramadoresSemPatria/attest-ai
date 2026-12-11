import hmac
import secrets
from base64 import urlsafe_b64encode
from collections.abc import Awaitable, Callable, Mapping
from hashlib import sha256
from uuid import uuid4

from src.application.ports.auth import (
    IdentityProviderClient,
    OAuthAttempt,
    OAuthAttemptSealer,
    ProviderIdentity,
)
from src.application.use_cases.auth import SessionTokens
from src.domain.entities.account import Account
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.repositories.account_repository import AccountRepository
from src.domain.value_objects.email import normalize_email
from src.domain.value_objects.identity_provider import IdentityProvider
from src.utils.time import utc_now

SessionOpener = Callable[[Account], Awaitable[SessionTokens]]


class ProviderLoginUseCases:
    """Login with Google or GitHub (BR-016, ADR 0007).

    The account is found by its link to the provider account, then by the provider's verified e-mail, which it
    links; otherwise a verified account with no password is created. One account per e-mail, and a link never
    moves. The session is the one a password login opens, so it fails closed with Redis down (BR-012).
    """

    def __init__(
        self,
        accounts: AccountRepository,
        providers: Mapping[IdentityProvider, IdentityProviderClient],
        attempts: OAuthAttemptSealer,
        open_session: SessionOpener,
    ) -> None:
        self._accounts = accounts
        self._providers = providers
        self._attempts = attempts
        self._open_session = open_session

    def enabled(self) -> list[IdentityProvider]:
        """The providers with credentials, in a fixed order; the others are off (BR-016)."""
        return [provider for provider in IdentityProvider if provider in self._providers]

    def begin(self, provider: IdentityProvider) -> tuple[str, str]:
        """The provider's authorization URL and the sealed attempt for the cookie."""
        client = self._client(provider)
        attempt = OAuthAttempt(
            provider=provider,
            state=secrets.token_urlsafe(32),
            code_verifier=secrets.token_urlsafe(64),
            nonce=secrets.token_urlsafe(32),
        )
        url = client.authorize_url(
            state=attempt.state, code_challenge=_code_challenge(attempt.code_verifier), nonce=attempt.nonce
        )
        return url, self._attempts.seal(attempt)

    async def complete(
        self,
        provider: IdentityProvider,
        *,
        sealed_attempt: str | None,
        state: str | None,
        code: str | None,
        error: str | None,
    ) -> tuple[Account, SessionTokens]:
        client = self._client(provider)
        attempt = self._attempts.open(sealed_attempt) if sealed_attempt else None
        # The return must match the attempt this browser started: otherwise an attacker could log the victim
        # into the attacker's account with a code of their own (login CSRF).
        if (
            attempt is None
            or attempt.provider is not provider
            or state is None
            or not hmac.compare_digest(attempt.state.encode(), state.encode())
        ):
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        if error is not None or not code:  # the candidate cancelled, or the provider refused
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        identity = await client.fetch_identity(
            code=code, code_verifier=attempt.code_verifier, nonce=attempt.nonce
        )
        account = await self._resolve(provider, identity)
        return account, await self._open_session(account)

    def _client(self, provider: IdentityProvider) -> IdentityProviderClient:
        client = self._providers.get(provider)
        if client is None:
            raise AppError(ErrorCode.PROVIDER_DISABLED)
        return client

    async def _resolve(self, provider: IdentityProvider, identity: ProviderIdentity) -> Account:
        if identity.verified_email is None:
            raise AppError(ErrorCode.PROVIDER_EMAIL_NOT_VERIFIED)
        linked = await self._accounts.get_by_provider(provider, identity.subject)
        if linked is not None:
            return linked
        email = normalize_email(identity.verified_email)
        # Twice at most: a concurrent sign-up or provider login may take the e-mail between the read and the
        # insert, and then the second pass finds that account.
        for _ in range(2):
            account = await self._accounts.get_by_email(email)
            if account is not None:
                return await self._link(account, provider, identity.subject)
            now = utc_now()
            created = Account(
                id=uuid4(),
                email=email,
                password_hash=None,
                email_verified_at=now,
                created_at=now,
                google_sub=identity.subject if provider is IdentityProvider.GOOGLE else None,
                github_id=int(identity.subject) if provider is IdentityProvider.GITHUB else None,
            )
            if await self._accounts.add(created):
                return created
            linked = await self._accounts.get_by_provider(provider, identity.subject)
            if linked is not None:
                return linked
        raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)

    async def _link(self, account: Account, provider: IdentityProvider, subject: str) -> Account:
        if account.linked_subject(provider) is not None:  # already linked to another account of this provider
            raise AppError(ErrorCode.PROVIDER_ALREADY_LINKED)
        now = utc_now()
        # A password set on an e-mail nobody proved may belong to whoever signed up with someone else's
        # e-mail first: it goes, and the owner can set one through password recovery (BR-013).
        linked = await self._accounts.link_provider(
            account.id,
            provider,
            subject,
            verified_at=account.email_verified_at or now,
            password_cleared_at=None if account.is_verified else now,
        )
        if not linked:
            raise AppError(ErrorCode.PROVIDER_ALREADY_LINKED)
        updated = await self._accounts.get_by_id(account.id)
        if updated is None:
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        return updated


def _code_challenge(code_verifier: str) -> str:
    """PKCE S256: the unpadded base64url SHA-256 of the verifier (RFC 7636)."""
    return urlsafe_b64encode(sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
