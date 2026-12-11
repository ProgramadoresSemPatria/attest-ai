"""BR-016: the Google and GitHub clients, against canned HTTP answers (httpx.MockTransport).

Nothing here calls Google or GitHub: the answers follow their documented shapes, so a change on their side is
not caught.
"""

import logging
from collections.abc import Callable
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest

from src.application.ports.auth import ProviderIdentity
from src.domain.exceptions.errors import AppError, ErrorCode
from src.infrastructure.identity.github import GitHubIdentityProvider
from src.infrastructure.identity.google import GoogleIdentityProvider
from src.utils.time import utc_now

pytestmark = pytest.mark.anyio

CLIENT_ID = "client-id-1"
REDIRECT = "https://web.example/api/v1/auth/google/callback"
CODE = "code-secret-1"
VERIFIER = "verifier-1"
NONCE = "nonce-1"
EMAIL = "ana@example.com"
ACCESS_TOKEN = "gho_token-secret-1"

Handler = Callable[[httpx.Request], httpx.Response]


def form_of(request: httpx.Request) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(request.content.decode()).items()}


# Google (OpenID Connect).


def id_token(**overrides: object) -> str:
    now = utc_now()
    claims: dict[str, object] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": now + timedelta(minutes=5),
        "iat": now,
        "sub": "google-1",
        "nonce": NONCE,
        "email": EMAIL,
        "email_verified": True,
    }
    claims.update(overrides)
    for name in [name for name, value in claims.items() if value is None]:
        del claims[name]
    # Any key: a token read straight from Google's token endpoint is not signature-checked (OIDC 3.1.3.7).
    return jwt.encode(claims, "any-key-the-client-never-checks-0123", algorithm="HS256")


def google(handler: Handler) -> GoogleIdentityProvider:
    return GoogleIdentityProvider(
        CLIENT_ID, "client-secret-1", REDIRECT, transport=httpx.MockTransport(handler)
    )


def token_answer(token: str) -> Handler:
    return lambda _: httpx.Response(200, json={"id_token": token, "access_token": ACCESS_TOKEN})


async def google_identity(handler: Handler) -> ProviderIdentity:
    client = google(handler)
    try:
        return await client.fetch_identity(code=CODE, code_verifier=VERIFIER, nonce=NONCE)
    finally:
        await client.aclose()


async def test_br016_google_authorize_url_asks_for_openid_email_with_pkce_and_nonce() -> None:
    url = google(token_answer(id_token())).authorize_url(
        state="state-1", code_challenge="challenge-1", nonce=NONCE
    )

    parts = urlsplit(url)
    query = {key: values[0] for key, values in parse_qs(parts.query).items()}
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    assert query["scope"] == "openid email"
    assert query["state"] == "state-1"
    assert query["nonce"] == NONCE
    assert query["code_challenge"] == "challenge-1"
    assert query["code_challenge_method"] == "S256"
    assert query["redirect_uri"] == REDIRECT


async def test_br016_google_exchange_sends_the_code_and_verifier_and_reads_the_identity() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id_token": id_token()})

    identity = await google_identity(answer)

    assert identity.subject == "google-1"
    assert identity.verified_email == EMAIL
    [request] = seen
    form = form_of(request)
    assert str(request.url) == "https://oauth2.googleapis.com/token"
    assert (form["grant_type"], form["code"], form["code_verifier"]) == ("authorization_code", CODE, VERIFIER)
    assert form["redirect_uri"] == REDIRECT


@pytest.mark.parametrize("verified", [False, "false", None])
async def test_br016_google_email_not_marked_verified_is_not_vouched_for(verified: object) -> None:
    identity = await google_identity(token_answer(id_token(email_verified=verified)))

    assert identity.subject == "google-1"
    assert identity.verified_email is None


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(id_token(nonce="another-nonce"), id="nonce of another attempt"),
        pytest.param(id_token(nonce=None), id="no nonce"),
        pytest.param(id_token(aud="another-client"), id="issued to another client"),
        pytest.param(id_token(iss="https://evil.example"), id="another issuer"),
        pytest.param(id_token(exp=utc_now() - timedelta(minutes=5)), id="expired"),
        pytest.param(id_token(sub=None), id="no subject"),
        pytest.param(id_token(sub=""), id="empty subject"),
        pytest.param("not-a-jwt", id="not a token"),
    ],
)
async def test_br016_google_refuses_an_id_token_that_does_not_check_out(token: str) -> None:
    with pytest.raises(AppError) as refused:
        await google_identity(token_answer(token))

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(lambda _: httpx.Response(400, json={"error": "invalid_grant"}), id="code refused"),
        pytest.param(lambda _: httpx.Response(200, json={"access_token": ACCESS_TOKEN}), id="no id token"),
        pytest.param(lambda _: httpx.Response(200, json=["id_token"]), id="not an object"),
        pytest.param(lambda _: httpx.Response(200, text="<html>"), id="not json"),
    ],
)
async def test_br016_google_refuses_a_failed_exchange(answer: Handler) -> None:
    with pytest.raises(AppError) as refused:
        await google_identity(answer)

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED


async def test_br016_google_network_failure_is_refused_and_logs_no_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with caplog.at_level(logging.WARNING), pytest.raises(AppError) as refused:
        await google_identity(down)

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED
    assert "ConnectTimeout" in caplog.text
    for secret in (CODE, VERIFIER, "client-secret-1"):
        assert secret not in caplog.text


# GitHub (OAuth 2 with two API reads).


def github_api(
    *,
    token: dict[str, object] | None = None,
    user: object = None,
    emails: object = None,
    seen: list[httpx.Request] | None = None,
) -> Handler:
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        match request.url.path:
            case "/login/oauth/access_token":
                return httpx.Response(
                    200, json=token if token is not None else {"access_token": ACCESS_TOKEN}
                )
            case "/user":
                return httpx.Response(200, json=user if user is not None else {"id": 4242, "login": "ana"})
            case "/user/emails":
                default = [{"email": EMAIL, "primary": True, "verified": True}]
                return httpx.Response(200, json=emails if emails is not None else default)
        return httpx.Response(404)

    return answer


async def github_identity(handler: Handler) -> ProviderIdentity:
    client = GitHubIdentityProvider(
        CLIENT_ID, "client-secret-1", REDIRECT, transport=httpx.MockTransport(handler)
    )
    try:
        return await client.fetch_identity(code=CODE, code_verifier=VERIFIER, nonce=NONCE)
    finally:
        await client.aclose()


async def test_br016_github_authorize_url_asks_only_for_the_email_scope_with_pkce() -> None:
    client = GitHubIdentityProvider(CLIENT_ID, "client-secret-1", REDIRECT)
    url = client.authorize_url(state="state-1", code_challenge="challenge-1", nonce=NONCE)
    await client.aclose()

    query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
    assert url.startswith("https://github.com/login/oauth/authorize?")
    assert query["scope"] == "user:email"
    assert (query["state"], query["code_challenge"], query["code_challenge_method"]) == (
        "state-1",
        "challenge-1",
        "S256",
    )


async def test_br016_github_reads_the_id_and_the_primary_verified_email() -> None:
    seen: list[httpx.Request] = []

    identity = await github_identity(github_api(seen=seen))

    assert identity.subject == "4242"
    assert identity.verified_email == EMAIL
    exchange, *reads = seen
    assert (form_of(exchange)["code"], form_of(exchange)["code_verifier"]) == (CODE, VERIFIER)
    assert [request.url.path for request in reads] == ["/user", "/user/emails"]
    assert all(request.headers["authorization"] == f"Bearer {ACCESS_TOKEN}" for request in reads)


@pytest.mark.parametrize(
    "emails",
    [
        pytest.param([{"email": EMAIL, "primary": True, "verified": False}], id="primary not verified"),
        pytest.param(
            [
                {"email": EMAIL, "primary": True, "verified": False},
                {"email": "other@example.com", "primary": False, "verified": True},
            ],
            id="only a secondary e-mail verified",
        ),
        pytest.param([{"email": EMAIL, "primary": True, "verified": "true"}], id="verified is not a boolean"),
        pytest.param([], id="no e-mail"),
        pytest.param({"email": EMAIL}, id="not a list"),
    ],
)
async def test_br016_github_without_a_verified_primary_email_is_not_vouched_for(emails: object) -> None:
    identity = await github_identity(github_api(emails=emails))

    assert identity.subject == "4242"
    assert identity.verified_email is None


@pytest.mark.parametrize(
    "user",
    [
        pytest.param({"login": "ana"}, id="no id"),
        pytest.param({"id": "4242"}, id="id as text"),
        pytest.param({"id": True}, id="id as boolean"),
        pytest.param({"id": 0}, id="id zero"),
        pytest.param([{"id": 4242}], id="not an object"),
    ],
)
async def test_br016_github_refuses_a_user_without_a_valid_id(user: object) -> None:
    with pytest.raises(AppError) as refused:
        await github_identity(github_api(user=user))

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED


async def test_br016_github_refused_code_is_refused_and_logs_no_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # GitHub answers 200 with an `error` field when it refuses the code.
    answer = github_api(token={"error": "bad_verification_code"})

    with caplog.at_level(logging.WARNING), pytest.raises(AppError) as refused:
        await github_identity(answer)

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED
    for secret in (CODE, VERIFIER, "client-secret-1"):
        assert secret not in caplog.text


async def test_br016_github_api_failure_is_refused_and_logs_no_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": ACCESS_TOKEN})
        return httpx.Response(401, json={"message": "Bad credentials"})

    with caplog.at_level(logging.WARNING), pytest.raises(AppError) as refused:
        await github_identity(answer)

    assert refused.value.code is ErrorCode.PROVIDER_LOGIN_FAILED
    assert "HTTP 401" in caplog.text
    assert ACCESS_TOKEN not in caplog.text
