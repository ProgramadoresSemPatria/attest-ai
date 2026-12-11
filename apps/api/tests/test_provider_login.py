"""BR-016: login with Google or GitHub, through the API's start and callback routes.

The providers are fakes that return a chosen identity, so these tests cover the flow, the account rules and
the browser binding (ADR 0007); the real Google and GitHub clients are in test_identity_providers.py.
"""

from base64 import urlsafe_b64encode
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import pytest
from fakeredis import FakeAsyncRedis, FakeServer
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from src.application.ports.auth import IdentityProviderClient, OAuthAttempt, ProviderIdentity
from src.application.use_cases.provider_login import ProviderLoginUseCases
from src.domain.entities.account import Account
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL, OAUTH_ATTEMPT_TTL
from src.domain.value_objects.identity_provider import IdentityProvider
from src.infrastructure.cryptography.access_tokens import JwtAccessTokens
from src.infrastructure.cryptography.oauth_attempts import JwtOAuthAttemptSealer
from src.infrastructure.database.account_repository import SqlAccountRepository
from src.infrastructure.database.engine import create_session_factory
from src.infrastructure.database.models import Base
from src.main import create_app
from src.utils.time import utc_now
from tests.conftest import SECRET, Outbox, make_auth, make_settings
from tests.support import ACCESS, AUTH, PASSWORD, REFRESH, create_verified_account, creds, error_code

pytestmark = pytest.mark.anyio

GOOGLE = IdentityProvider.GOOGLE
GITHUB = IdentityProvider.GITHUB
OAUTH = "attest_oauth"
EMAIL = "ana@example.com"


@dataclass
class FakeProvider:
    """Answers the code exchange with `identity`, or fails like a real client when it is None."""

    identity: ProviderIdentity | None = None
    exchanges: list[tuple[str, str]] = field(default_factory=list)  # (code_verifier, nonce) per exchange

    def authorize_url(self, *, state: str, code_challenge: str, nonce: str) -> str:
        query = {"state": state, "code_challenge": code_challenge, "nonce": nonce}
        return f"https://provider.example/authorize?{urlencode(query)}"

    async def fetch_identity(self, *, code: str, code_verifier: str, nonce: str) -> ProviderIdentity:
        self.exchanges.append((code_verifier, nonce))
        if self.identity is None:
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        return self.identity


@dataclass
class World:
    http: AsyncClient
    accounts: SqlAccountRepository
    providers: dict[IdentityProvider, FakeProvider]


@asynccontextmanager
async def open_world(
    redis_server: FakeServer, outbox: Outbox, enabled: tuple[IdentityProvider, ...]
) -> AsyncIterator[World]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    redis = FakeAsyncRedis(server=redis_server, decode_responses=True)
    accounts = SqlAccountRepository(create_session_factory(engine))
    auth = make_auth(accounts, redis, outbox)
    providers = {provider: FakeProvider() for provider in enabled}
    clients: dict[IdentityProvider, IdentityProviderClient] = dict(providers)
    provider_login = ProviderLoginUseCases(
        accounts=accounts,
        providers=clients,
        attempts=JwtOAuthAttemptSealer(SECRET, OAUTH_ATTEMPT_TTL),
        open_session=auth.open_session,
    )
    app = create_app(make_settings(), auth=auth, provider_login=provider_login)
    transport = ASGITransport(app=app, client=("203.0.113.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield World(http, accounts, providers)
    await redis.aclose()
    await engine.dispose()


@pytest.fixture
async def world(redis_server: FakeServer, outbox: Outbox) -> AsyncIterator[World]:
    async with open_world(redis_server, outbox, (GOOGLE, GITHUB)) as opened:
        yield opened


def query_of(url: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def cookie_names(response: Response) -> set[str]:
    return {cookie.split("=", 1)[0] for cookie in response.headers.get_list("set-cookie")}


async def start(http: AsyncClient, provider: IdentityProvider) -> dict[str, str]:
    """Leave for the provider; the query of the provider URL (state, code_challenge, nonce)."""
    response = await http.get(f"{AUTH}/{provider}/start")
    assert response.status_code == 302
    return query_of(response.headers["location"])


async def come_back(
    http: AsyncClient, provider: IdentityProvider, state: str, error: str | None = None
) -> Response:
    params = {"state": state, "code": "provider-code"}
    if error is not None:
        params["error"] = error
    return await http.get(f"{AUTH}/{provider}/callback", params=params)


async def log_in_with(
    world: World, provider: IdentityProvider, subject: str, email: str, *, verified: bool = True
) -> Response:
    world.http.cookies.clear()
    world.providers[provider].identity = ProviderIdentity(
        subject=subject, verified_email=email if verified else None
    )
    state = (await start(world.http, provider))["state"]
    return await come_back(world.http, provider, state)


def assert_logged_in(response: Response) -> None:
    assert response.status_code == 302
    assert response.headers["location"] == "/"
    assert {ACCESS, REFRESH} <= cookie_names(response)


def assert_refused(response: Response, code: ErrorCode) -> None:
    assert response.status_code == 302
    assert response.headers["location"] == f"/login?{urlencode({'error': code.value})}"
    assert not {ACCESS, REFRESH} & cookie_names(response)


async def session_of(http: AsyncClient) -> dict[str, object]:
    response = await http.get(f"{AUTH}/session")
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


# The account rules (BR-016).


async def test_br016_new_email_creates_a_verified_account_without_sending_a_code(
    world: World, outbox: Outbox
) -> None:
    response = await log_in_with(world, GOOGLE, "google-1", EMAIL)

    assert_logged_in(response)
    session = await session_of(world.http)
    assert session["email"] == EMAIL
    assert session["emailVerified"] is True
    assert outbox.sent == []
    account = await world.accounts.get_by_email(EMAIL)
    assert account is not None
    assert account.password_hash is None
    assert account.google_sub == "google-1"


@pytest.mark.parametrize(("provider", "subject"), [(GOOGLE, "google-1"), (GITHUB, "4242")])
async def test_br016_verified_account_is_linked_and_its_password_still_works(
    world: World, outbox: Outbox, provider: IdentityProvider, subject: str
) -> None:
    await create_verified_account(world.http, outbox, EMAIL)
    before = await world.accounts.get_by_email(EMAIL)
    assert before is not None

    response = await log_in_with(world, provider, subject, EMAIL)

    assert_logged_in(response)
    assert (await session_of(world.http))["id"] == str(before.id)
    after = await world.accounts.get_by_email(EMAIL)
    assert after is not None
    assert after.linked_subject(provider) == subject
    world.http.cookies.clear()
    assert (await world.http.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


async def test_br016_unverified_account_is_verified_and_loses_its_password(world: World) -> None:
    # Someone signed up first with this e-mail and never proved it; the provider proves who owns it.
    assert (await world.http.post(f"{AUTH}/sign-up", json=creds(EMAIL))).status_code == 202
    squatted = await world.accounts.get_by_email(EMAIL)
    assert squatted is not None

    response = await log_in_with(world, GOOGLE, "google-1", EMAIL)

    assert_logged_in(response)
    session = await session_of(world.http)
    assert session["id"] == str(squatted.id)
    assert session["emailVerified"] is True
    world.http.cookies.clear()
    old_password = await world.http.post(f"{AUTH}/login", json=creds(EMAIL))
    unknown = await world.http.post(f"{AUTH}/login", json=creds("nobody@example.com"))
    assert old_password.status_code == unknown.status_code == 401
    assert old_password.json() == unknown.json()


async def test_br016_account_linked_to_both_providers_logs_in_with_either(world: World) -> None:
    assert_logged_in(await log_in_with(world, GOOGLE, "google-1", EMAIL))
    account_id = (await session_of(world.http))["id"]

    assert_logged_in(await log_in_with(world, GITHUB, "4242", EMAIL))
    assert (await session_of(world.http))["id"] == account_id
    assert_logged_in(await log_in_with(world, GOOGLE, "google-1", EMAIL))
    assert (await session_of(world.http))["id"] == account_id

    account = await world.accounts.get_by_email(EMAIL)
    assert account is not None
    assert (account.google_sub, account.github_id) == ("google-1", 4242)


@pytest.mark.parametrize(
    ("provider", "first", "second"), [(GOOGLE, "google-1", "google-2"), (GITHUB, "1", "2")]
)
async def test_br016_email_of_an_account_linked_to_another_provider_account_is_refused(
    world: World, provider: IdentityProvider, first: str, second: str
) -> None:
    assert_logged_in(await log_in_with(world, provider, first, EMAIL))

    response = await log_in_with(world, provider, second, EMAIL)

    assert_refused(response, ErrorCode.PROVIDER_ALREADY_LINKED)
    account = await world.accounts.get_by_email(EMAIL)
    assert account is not None
    assert account.linked_subject(provider) == first
    assert await world.accounts.get_by_provider(provider, second) is None


async def test_br016_a_link_never_moves_to_the_account_of_a_new_email(world: World, outbox: Outbox) -> None:
    # The provider account now reports another e-mail, one that has its own account here.
    assert_logged_in(await log_in_with(world, GOOGLE, "google-1", EMAIL))
    linked_id = (await session_of(world.http))["id"]
    other = "other@example.com"
    await create_verified_account(world.http, outbox, other)

    response = await log_in_with(world, GOOGLE, "google-1", other)

    assert_logged_in(response)
    assert (await session_of(world.http))["id"] == linked_id
    other_account = await world.accounts.get_by_email(other)
    assert other_account is not None
    assert other_account.google_sub is None


async def test_br016_storage_never_overwrites_or_moves_a_link(world: World, outbox: Outbox) -> None:
    # The use case checks first; storage refuses again, for two logins racing past that check.
    assert_logged_in(await log_in_with(world, GOOGLE, "google-1", EMAIL))
    linked = await world.accounts.get_by_email(EMAIL)
    other_email = "other@example.com"
    await create_verified_account(world.http, outbox, other_email)
    other = await world.accounts.get_by_email(other_email)
    assert linked is not None
    assert other is not None
    now = utc_now()

    overwritten = await world.accounts.link_provider(
        linked.id, GOOGLE, "google-2", verified_at=now, password_cleared_at=None
    )
    moved = await world.accounts.link_provider(
        other.id, GOOGLE, "google-1", verified_at=now, password_cleared_at=None
    )

    assert (overwritten, moved) == (False, False)
    after = await world.accounts.get_by_provider(GOOGLE, "google-1")
    assert after is not None
    assert after.id == linked.id
    other_after = await world.accounts.get_by_email(other_email)
    assert other_after is not None
    assert other_after.google_sub is None


@pytest.mark.parametrize("provider", [GOOGLE, GITHUB])
async def test_br016_unverified_provider_email_is_refused_and_creates_nothing(
    world: World, provider: IdentityProvider
) -> None:
    response = await log_in_with(world, provider, "77", EMAIL, verified=False)

    assert_refused(response, ErrorCode.PROVIDER_EMAIL_NOT_VERIFIED)
    assert await world.accounts.get_by_email(EMAIL) is None
    assert await world.accounts.get_by_provider(provider, "77") is None


async def test_br016_unverified_provider_email_does_not_link_an_existing_account(
    world: World, outbox: Outbox
) -> None:
    await create_verified_account(world.http, outbox, EMAIL)

    response = await log_in_with(world, GOOGLE, "google-1", EMAIL, verified=False)

    assert_refused(response, ErrorCode.PROVIDER_EMAIL_NOT_VERIFIED)
    account = await world.accounts.get_by_email(EMAIL)
    assert account is not None
    assert account.google_sub is None


async def test_br016_password_login_on_a_provider_account_looks_like_a_wrong_password(world: World) -> None:
    assert_logged_in(await log_in_with(world, GITHUB, "4242", EMAIL))
    world.http.cookies.clear()

    provider_account = await world.http.post(f"{AUTH}/login", json=creds(EMAIL))
    unknown = await world.http.post(f"{AUTH}/login", json=creds("nobody@example.com"))

    assert provider_account.status_code == unknown.status_code == 401
    assert provider_account.json() == unknown.json()


async def test_br016_provider_account_sets_its_first_password_through_reset(
    world: World, outbox: Outbox
) -> None:
    # BR-013: an account created through a provider gets a password the same way a forgotten one is reset.
    assert_logged_in(await log_in_with(world, GOOGLE, "google-1", EMAIL))
    world.http.cookies.clear()
    assert (await world.http.post(f"{AUTH}/forgot-password", json={"email": EMAIL})).status_code == 202
    code = outbox.last_code("reset", EMAIL)
    reset = {"email": EMAIL, "code": code, "newPassword": PASSWORD}
    assert (await world.http.post(f"{AUTH}/reset-password", json=reset)).status_code == 200

    assert (await world.http.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


# The return is accepted only in the browser that started the login, within 10 minutes (BR-016, ADR 0007).


async def test_br016_start_sets_a_short_lived_httponly_attempt_cookie(world: World) -> None:
    response = await world.http.get(f"{AUTH}/google/start")

    assert response.status_code == 302
    assert response.headers["location"].startswith("https://provider.example/authorize?")
    assert response.headers["cache-control"] == "no-store"
    [cookie] = [c.lower() for c in response.headers.get_list("set-cookie")]
    assert cookie.startswith(f"{OAUTH}=")
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert f"max-age={OAUTH_ATTEMPT_TTL}" in cookie
    assert "path=/api/v1/auth" in cookie


async def test_br016_the_provider_gets_the_pkce_verifier_and_nonce_of_this_attempt(world: World) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    sent = await start(world.http, GOOGLE)

    assert_logged_in(await come_back(world.http, GOOGLE, sent["state"]))

    [(verifier, nonce)] = world.providers[GOOGLE].exchanges
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == sent["code_challenge"]
    assert nonce == sent["nonce"]


async def test_br016_callback_clears_the_attempt_cookie_and_sends_no_referrer(world: World) -> None:
    response = await log_in_with(world, GOOGLE, "google-1", EMAIL)

    assert_logged_in(response)
    [cleared] = [c for c in response.headers.get_list("set-cookie") if c.startswith(f"{OAUTH}=")]
    assert "max-age=0" in cleared.lower()
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


async def test_br016_return_in_another_browser_is_refused(world: World) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    state = (await start(world.http, GOOGLE))["state"]
    world.http.cookies.clear()  # the victim's browser: the attacker's state, but no attempt cookie

    response = await come_back(world.http, GOOGLE, state)

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)
    assert world.providers[GOOGLE].exchanges == []
    assert await world.accounts.get_by_email(EMAIL) is None


async def test_br016_return_with_another_state_is_refused(world: World) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    await start(world.http, GOOGLE)

    response = await come_back(world.http, GOOGLE, "a-state-this-browser-never-started")

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)
    assert world.providers[GOOGLE].exchanges == []


async def test_br016_return_to_another_provider_is_refused(world: World) -> None:
    world.providers[GITHUB].identity = ProviderIdentity(subject="4242", verified_email=EMAIL)
    state = (await start(world.http, GOOGLE))["state"]

    response = await come_back(world.http, GITHUB, state)

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)
    assert world.providers[GITHUB].exchanges == []


async def test_br016_return_after_ten_minutes_is_refused(world: World) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    attempt = OAuthAttempt(provider=GOOGLE, state="state-1", code_verifier="verifier-1", nonce="nonce-1")
    expired = JwtOAuthAttemptSealer(SECRET, -1).seal(attempt)  # same key as the app's, already expired

    response = await world.http.get(
        f"{AUTH}/google/callback",
        params={"state": "state-1", "code": "provider-code"},
        headers={"cookie": f"{OAUTH}={expired}"},
    )

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)
    assert world.providers[GOOGLE].exchanges == []


async def test_br016_cancelled_or_refused_at_the_provider_opens_no_session(world: World) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    state = (await start(world.http, GOOGLE))["state"]

    response = await come_back(world.http, GOOGLE, state, error="access_denied")

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)
    assert world.providers[GOOGLE].exchanges == []


async def test_br016_failed_code_exchange_opens_no_session(world: World) -> None:
    world.providers[GOOGLE].identity = None  # the provider client failed (network, refused code, bad token)
    state = (await start(world.http, GOOGLE))["state"]

    response = await come_back(world.http, GOOGLE, state)

    assert_refused(response, ErrorCode.PROVIDER_LOGIN_FAILED)


async def test_br016_login_fails_closed_with_the_session_store_down(
    world: World, redis_server: FakeServer
) -> None:
    world.providers[GOOGLE].identity = ProviderIdentity(subject="google-1", verified_email=EMAIL)
    state = (await start(world.http, GOOGLE))["state"]
    redis_server.connected = False

    response = await come_back(world.http, GOOGLE, state)

    assert_refused(response, ErrorCode.SERVICE_UNAVAILABLE)


# A provider without credentials is off (BR-016).


async def test_br016_provider_without_credentials_is_off(redis_server: FakeServer, outbox: Outbox) -> None:
    async with open_world(redis_server, outbox, (GOOGLE,)) as google_only:
        http = google_only.http

        listed = await http.get(f"{AUTH}/providers")
        started = await http.get(f"{AUTH}/github/start")
        returned = await http.get(f"{AUTH}/github/callback", params={"state": "s", "code": "c"})

        assert listed.json() == {"providers": ["google"]}
        assert started.status_code == 404
        assert error_code(started) == ErrorCode.PROVIDER_DISABLED
        assert OAUTH not in cookie_names(started)
        assert_refused(returned, ErrorCode.PROVIDER_DISABLED)
        await create_verified_account(http, outbox, EMAIL)
        assert (await http.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


async def test_br016_both_providers_listed_in_a_fixed_order(world: World) -> None:
    assert (await world.http.get(f"{AUTH}/providers")).json() == {"providers": ["google", "github"]}


async def test_br016_auth_off_lists_no_provider_and_refuses_to_start(client: AsyncClient) -> None:
    # The `client` app has password auth but no provider login wired, as when auth has no Redis or database.
    assert (await client.get(f"{AUTH}/providers")).json() == {"providers": []}
    started = await client.get(f"{AUTH}/google/start")
    assert started.status_code == 503
    assert error_code(started) == ErrorCode.SERVICE_UNAVAILABLE


# The attempt cookie (ADR 0007) and the account invariant.


ATTEMPT = OAuthAttempt(provider=GITHUB, state="state-1", code_verifier="verifier-1", nonce="nonce-1")


def test_adr0007_attempt_round_trips() -> None:
    sealer = JwtOAuthAttemptSealer(SECRET, OAUTH_ATTEMPT_TTL)

    assert sealer.open(sealer.seal(ATTEMPT)) == ATTEMPT


def test_adr0007_tampered_or_foreign_attempt_is_refused() -> None:
    sealer = JwtOAuthAttemptSealer(SECRET, OAUTH_ATTEMPT_TTL)
    sealed = sealer.seal(ATTEMPT)
    header, payload, signature = sealed.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")

    assert sealer.open(f"{header}.{payload}.{flipped}") is None
    assert JwtOAuthAttemptSealer(b"another-secret-0123456789abcdef!", 600).open(sealed) is None
    assert sealer.open("not-a-token") is None


def test_adr0007_access_token_never_passes_for_an_attempt() -> None:
    # Same SECRET_KEY: the attempt key is derived from it, so an access token's signature does not match.
    access = JwtAccessTokens(SECRET, ACCESS_TOKEN_TTL).issue(uuid4(), utc_now())

    assert JwtOAuthAttemptSealer(SECRET, OAUTH_ATTEMPT_TTL).open(access) is None


def test_br016_account_needs_a_password_or_a_provider_link() -> None:
    now = utc_now()
    with pytest.raises(ValueError, match="BR-016"):
        Account(id=uuid4(), email=EMAIL, password_hash=None, email_verified_at=now, created_at=now)
