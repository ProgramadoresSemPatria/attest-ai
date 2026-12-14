from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from src.application.ports.auth import (
    AccessTokens,
    AttemptCounter,
    CodeCheck,
    CodePurpose,
    CodeStore,
    Mailer,
    PasswordHasher,
    RefreshTokenStore,
)
from src.domain.entities.account import Account
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies import auth_limits as limits
from src.domain.policies.password import is_strong_password
from src.domain.repositories.account_repository import AccountRepository
from src.domain.value_objects.email import normalize_email
from src.utils.time import utc_now


@dataclass(frozen=True, slots=True)
class SessionTokens:
    access: str
    refresh: str


class AuthUseCases:
    """Sign-up, login, session, password recovery and change (BR-011, BR-012, BR-013, BR-022).

    Answers never tell whether an e-mail has an account: sign-up, resend and reset requests
    return the same way for both, and login fails with one error for a wrong password or
    an unknown e-mail.

    A login session is a short access token, checked against the account in the database on
    every request, plus a refresh token in Redis (ADR 0006): an open session survives a Redis
    outage until its access token expires, while sign-up, login and refresh are refused.
    """

    def __init__(
        self,
        accounts: AccountRepository,
        hasher: PasswordHasher,
        access_tokens: AccessTokens,
        refresh_tokens: RefreshTokenStore,
        codes: CodeStore,
        attempts: AttemptCounter,
        mailer: Mailer,
    ) -> None:
        self._accounts = accounts
        self._hasher = hasher
        self._access_tokens = access_tokens
        self._refresh_tokens = refresh_tokens
        self._codes = codes
        self._attempts = attempts
        self._mailer = mailer

    async def sign_up(self, email: str, password: str, ip: str) -> None:
        email = normalize_email(email)
        _require_strong(password)
        await self._limit(f"sign_up:ip:{ip}", limits.SIGN_UPS_PER_IP_PER_HOUR, limits.HOUR)
        # Hash before the lookup so both branches cost the same bcrypt time.
        password_hash = await self._hasher.hash(password)
        if await self._accounts.get_by_email(email) is None:
            account = Account(
                id=uuid4(),
                email=email,
                password_hash=password_hash,
                email_verified_at=None,
                created_at=utc_now(),
            )
            if await self._accounts.add(account):
                await self._send_verification_code(email)
                return
        await self._mailer.send_account_exists(email)

    async def resend_verification(self, email: str) -> None:
        email = normalize_email(email)
        await self._limit(f"resend:{email}", limits.RESENDS_PER_EMAIL_PER_HOUR, limits.HOUR)
        account = await self._accounts.get_by_email(email)
        if account is not None and not account.is_verified:
            await self._send_verification_code(email)

    async def verify_email(self, email: str, code: str) -> tuple[Account, SessionTokens]:
        email = normalize_email(email)
        await self._consume_code("verify_email", email, code)
        account = await self._accounts.get_by_email(email)
        if account is None or account.is_verified:
            raise AppError(ErrorCode.INVALID_CODE)
        verified_at = utc_now()
        await self._accounts.mark_verified(account.id, verified_at)
        account = replace(account, email_verified_at=verified_at)
        return account, await self._open_session(account)

    async def login(self, email: str, password: str) -> tuple[Account, SessionTokens]:
        email = normalize_email(email)
        failures_key = f"login_failures:{email}"
        if await self._attempts.count(failures_key) >= limits.LOGIN_MAX_FAILURES:
            raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)
        account = await self._accounts.get_by_email(email)
        password_ok = await self._hasher.verify(password, account.password_hash if account else None)
        if account is None or not password_ok:
            await self._attempts.increment(failures_key, limits.LOGIN_WINDOW)
            raise AppError(ErrorCode.INVALID_CREDENTIALS)
        # Checked only after the right password, so it does not reveal which e-mails exist.
        if not account.is_verified:
            raise AppError(ErrorCode.EMAIL_NOT_VERIFIED)
        await self._attempts.reset(failures_key)
        return account, await self._open_session(account)

    async def refresh(self, refresh_token: str | None) -> tuple[Account, SessionTokens]:
        grant = await self._refresh_tokens.consume(refresh_token) if refresh_token else None
        if grant is None:
            raise AppError(ErrorCode.UNAUTHENTICATED)
        account = await self._accounts.get_by_id(grant.account_id)
        if account is None or not account.accepts_session_from(grant.session_started_at):
            raise AppError(ErrorCode.UNAUTHENTICATED)
        return account, await self._open_session(account, grant.session_started_at, grant.family)

    async def logout(self, refresh_token: str | None) -> None:
        # The access token is not revoked: it lapses on its own within ACCESS_TOKEN_TTL.
        if refresh_token:
            await self._refresh_tokens.revoke(refresh_token)

    async def current_account(self, access_token: str | None) -> Account:
        """The session's account; reads the database only, never Redis."""
        claims = self._access_tokens.read(access_token) if access_token else None
        if claims is None:
            raise AppError(ErrorCode.UNAUTHENTICATED)
        account = await self._accounts.get_by_id(claims.account_id)
        if account is None or not account.accepts_session_from(claims.session_started_at):
            raise AppError(ErrorCode.UNAUTHENTICATED)
        return account

    async def request_password_reset(self, email: str) -> None:
        email = normalize_email(email)
        await self._limit(f"reset_request:{email}", limits.RESET_REQUESTS_PER_EMAIL_PER_HOUR, limits.HOUR)
        if await self._accounts.get_by_email(email) is None:
            return
        code = await self._codes.issue("reset_password", email, limits.RESET_CODE_TTL)
        await self._mailer.send_reset_code(email, code)

    async def reset_password(self, email: str, code: str, new_password: str) -> None:
        email = normalize_email(email)
        _require_strong(new_password)
        await self._consume_code("reset_password", email, code)
        account = await self._accounts.get_by_email(email)
        if account is None:
            raise AppError(ErrorCode.INVALID_CODE)
        password_hash = await self._hasher.hash(new_password)
        now = utc_now()
        # The code arrived in the mailbox, which also proves the e-mail. Sessions that started
        # before `now` end on their next request or refresh, with no Redis lookup needed.
        await self._accounts.set_password(account.id, password_hash, account.email_verified_at or now, now)
        await self._attempts.reset(f"login_failures:{email}")

    async def change_password(
        self, account: Account, current_password: str, new_password: str
    ) -> tuple[Account, SessionTokens]:
        """Swap the password of a logged-in account (BR-022): every other session ends, and the returned
        one replaces the caller's. An account with no password never matches, so it is refused."""
        _require_strong(new_password)
        failures_key = f"password_change_failures:{account.id}"
        if await self._attempts.count(failures_key) >= limits.LOGIN_MAX_FAILURES:
            raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)
        if not await self._hasher.verify(current_password, account.password_hash):
            await self._attempts.increment(failures_key, limits.LOGIN_WINDOW)
            raise AppError(ErrorCode.CURRENT_PASSWORD_INCORRECT)
        password_hash = await self._hasher.hash(new_password)
        now = utc_now()
        await self._accounts.set_password(account.id, password_hash, account.email_verified_at or now, now)
        await self._attempts.reset(failures_key)
        return account, await self._open_session(account, now)

    async def open_session(self, account: Account) -> SessionTokens:
        """A new login for an account another flow already authenticated (provider login, BR-016)."""
        return await self._open_session(account)

    async def _open_session(
        self, account: Account, started_at: datetime | None = None, family: str | None = None
    ) -> SessionTokens:
        """A new login when `family` is None; otherwise a refresh that keeps its start time."""
        started_at = started_at or utc_now()
        refresh = await self._refresh_tokens.issue(account.id, started_at, family)
        return SessionTokens(access=self._access_tokens.issue(account.id, started_at), refresh=refresh)

    async def _send_verification_code(self, email: str) -> None:
        code = await self._codes.issue("verify_email", email, limits.VERIFY_CODE_TTL)
        await self._mailer.send_verification_code(email, code)

    async def _consume_code(self, purpose: CodePurpose, email: str, code: str) -> None:
        result = await self._codes.check(purpose, email, code, limits.CODE_MAX_ATTEMPTS)
        if result is CodeCheck.LOCKED:
            raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)
        if result is not CodeCheck.OK:
            raise AppError(ErrorCode.INVALID_CODE)

    async def _limit(self, key: str, limit: int, window_seconds: int) -> None:
        if await self._attempts.increment(key, window_seconds) > limit:
            raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)


def _require_strong(password: str) -> None:
    if not is_strong_password(password):
        raise AppError(ErrorCode.WEAK_PASSWORD)
