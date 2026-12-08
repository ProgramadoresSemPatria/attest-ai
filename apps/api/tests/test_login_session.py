"""BR-012: login and session."""

from uuid import UUID, uuid4

import pytest
from fakeredis import FakeServer
from httpx import AsyncClient

from src.infrastructure.cryptography.access_tokens import JwtAccessTokens
from src.utils.time import utc_now
from tests.conftest import FRONTEND_ORIGIN, SECRET, Outbox
from tests.support import ACCESS, AUTH, REFRESH, create_verified_account, creds, error_code

pytestmark = pytest.mark.anyio

EMAIL = "bia@example.com"


async def login(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


async def test_br012_wrong_password_and_unknown_email_look_the_same(
    client: AsyncClient, outbox: Outbox
) -> None:
    await create_verified_account(client, outbox, EMAIL)

    wrong = await client.post(f"{AUTH}/login", json=creds(EMAIL, "Wrong-pass-1"))
    unknown = await client.post(f"{AUTH}/login", json=creds("nobody@example.com"))

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_br012_sixth_failed_login_is_refused(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    for _ in range(5):
        assert (await client.post(f"{AUTH}/login", json=creds(EMAIL, "Wrong-pass-1"))).status_code == 401

    response = await client.post(f"{AUTH}/login", json=creds(EMAIL))

    assert response.status_code == 429


async def test_br012_session_cookies_are_httponly_and_samesite(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)

    response = await client.post(f"{AUTH}/login", json=creds(EMAIL))

    cookies = {c.split("=", 1)[0]: c.lower() for c in response.headers.get_list("set-cookie")}
    assert set(cookies) == {ACCESS, REFRESH}
    for cookie in cookies.values():
        assert "httponly" in cookie
        assert "samesite=lax" in cookie
    assert "max-age=3600" in cookies[ACCESS]
    assert "path=/api;" in cookies[REFRESH] or cookies[REFRESH].endswith("path=/api")
    assert response.headers["cache-control"] == "no-store"


async def test_br012_session_shows_the_logged_in_account(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)

    response = await client.get(f"{AUTH}/session")

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL


async def test_br012_session_without_cookie_is_refused(client: AsyncClient) -> None:
    assert (await client.get(f"{AUTH}/session")).status_code == 401


async def test_br012_forged_or_expired_access_token_is_refused(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)
    real = client.cookies[ACCESS]
    account_id = (await client.get(f"{AUTH}/session")).json()["id"]
    client.cookies.clear()

    forged = JwtAccessTokens(b"another-secret-0123456789abcdef!", 3600).issue(uuid4(), utc_now())
    expired = JwtAccessTokens(SECRET, -1).issue(UUID(account_id), utc_now())
    for token in (forged, expired, real + "x"):
        client.cookies.set(ACCESS, token)
        response = await client.get(f"{AUTH}/session")
        assert response.status_code == 401
        assert error_code(response) == "UNAUTHENTICATED"


async def test_br012_open_session_survives_redis_down(
    client: AsyncClient, outbox: Outbox, redis_server: FakeServer
) -> None:
    await login(client, outbox)
    redis_server.connected = False

    assert (await client.get(f"{AUTH}/session")).status_code == 200


async def test_br012_login_and_refresh_fail_closed_when_redis_is_down(
    client: AsyncClient, outbox: Outbox, redis_server: FakeServer
) -> None:
    await login(client, outbox)
    redis_server.connected = False

    refreshed = await client.post(f"{AUTH}/refresh")
    client.cookies.clear()
    logged_in = await client.post(f"{AUTH}/login", json=creds(EMAIL))

    assert refreshed.status_code == logged_in.status_code == 503
    assert "set-cookie" not in refreshed.headers
    assert "set-cookie" not in logged_in.headers


async def test_br012_refresh_rotates_and_each_refresh_token_works_once(
    client: AsyncClient, outbox: Outbox
) -> None:
    await login(client, outbox)
    first = client.cookies[REFRESH]

    response = await client.post(f"{AUTH}/refresh")

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    assert client.cookies[REFRESH] != first
    assert (await client.get(f"{AUTH}/session")).status_code == 200


async def test_br012_replayed_refresh_token_ends_the_whole_login(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)
    stolen = client.cookies[REFRESH]
    await client.post(f"{AUTH}/refresh")
    current = client.cookies[REFRESH]
    client.cookies.clear()

    client.cookies.set(REFRESH, stolen, path="/api")
    replay = await client.post(f"{AUTH}/refresh")
    client.cookies.set(REFRESH, current, path="/api")
    after_replay = await client.post(f"{AUTH}/refresh")

    assert replay.status_code == 401
    assert after_replay.status_code == 401


async def test_br012_logout_ends_the_refresh_token(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)
    old_refresh = client.cookies[REFRESH]

    assert (await client.post(f"{AUTH}/logout")).status_code == 204
    assert not client.cookies
    client.cookies.set(REFRESH, old_refresh, path="/api")

    response = await client.post(f"{AUTH}/refresh")
    assert response.status_code == 401
    assert error_code(response) == "UNAUTHENTICATED"


async def test_br012_post_from_another_site_is_refused(client: AsyncClient) -> None:
    evil = await client.post(f"{AUTH}/login", json=creds(EMAIL), headers={"Origin": "https://evil.example"})
    ours = await client.post(f"{AUTH}/login", json=creds(EMAIL), headers={"Origin": FRONTEND_ORIGIN})

    assert evil.status_code == 403
    assert error_code(evil) == "FORBIDDEN_ORIGIN"
    assert ours.status_code == 401  # reached the login itself
