"""BR-022: password change while logged in."""

import pytest
from fakeredis import FakeServer
from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.infrastructure.database.models import AccountRow
from tests.conftest import Outbox
from tests.support import (
    ACCESS,
    AUTH,
    NEW_PASSWORD,
    PASSWORD,
    REFRESH,
    create_verified_account,
    creds,
    error_code,
)

pytestmark = pytest.mark.anyio

EMAIL = "caio@example.com"


async def login(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200


async def change(client: AsyncClient, current: str = PASSWORD, new: str = NEW_PASSWORD) -> Response:
    body = {"currentPassword": current, "newPassword": new}
    return await client.post(f"{AUTH}/change-password", json=body)


async def can_log_in(client: AsyncClient, password: str) -> bool:
    client.cookies.clear()
    return (await client.post(f"{AUTH}/login", json=creds(EMAIL, password))).status_code == 200


async def test_br022_swaps_the_password_keeps_this_session_and_ends_the_others(
    client: AsyncClient, outbox: Outbox
) -> None:
    await login(client, outbox)
    other_access, other_refresh = client.cookies[ACCESS], client.cookies[REFRESH]
    client.cookies.clear()
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL))).status_code == 200

    response = await change(client)

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    assert response.headers["cache-control"] == "no-store"
    assert (await client.get(f"{AUTH}/session")).status_code == 200
    assert (await client.post(f"{AUTH}/refresh")).status_code == 200
    client.cookies.clear()
    client.cookies.set(ACCESS, other_access)
    assert (await client.get(f"{AUTH}/session")).status_code == 401
    client.cookies.set(REFRESH, other_refresh, path="/api")
    assert (await client.post(f"{AUTH}/refresh")).status_code == 401
    assert not await can_log_in(client, PASSWORD)
    assert await can_log_in(client, NEW_PASSWORD)


async def test_br022_is_refused_without_a_session(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)

    assert (await change(client)).status_code == 401
    assert await can_log_in(client, PASSWORD)


async def test_br022_a_wrong_current_password_changes_nothing(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)

    response = await change(client, current="Wrong-pass-9")

    # Not a 401: the web would take that for an ended session.
    assert response.status_code == 400
    assert error_code(response) == "CURRENT_PASSWORD_INCORRECT"
    assert (await client.get(f"{AUTH}/session")).status_code == 200
    assert not await can_log_in(client, NEW_PASSWORD)
    assert await can_log_in(client, PASSWORD)


async def test_br022_a_weak_new_password_is_refused(client: AsyncClient, outbox: Outbox) -> None:
    await login(client, outbox)

    response = await change(client, new="weakpass")

    assert (response.status_code, error_code(response)) == (422, "WEAK_PASSWORD")
    assert await can_log_in(client, PASSWORD)


async def test_br022_sixth_try_after_five_wrong_passwords_is_refused(
    client: AsyncClient, outbox: Outbox
) -> None:
    await login(client, outbox)
    for _ in range(5):
        assert (await change(client, current="Wrong-pass-9")).status_code == 400

    assert (await change(client)).status_code == 429
    assert await can_log_in(client, PASSWORD)


async def test_br022_an_account_without_a_password_is_refused_and_says_so(
    client: AsyncClient, outbox: Outbox, db_engine: AsyncEngine
) -> None:
    await login(client, outbox)
    assert (await client.get(f"{AUTH}/session")).json()["hasPassword"] is True
    async with db_engine.begin() as connection:
        await connection.execute(update(AccountRow).values(password_hash=None, google_sub="synthetic"))

    assert (await client.get(f"{AUTH}/session")).json()["hasPassword"] is False
    assert error_code(await change(client)) == "CURRENT_PASSWORD_INCORRECT"


async def test_br022_fails_closed_when_redis_is_down(
    client: AsyncClient, outbox: Outbox, redis_server: FakeServer
) -> None:
    await login(client, outbox)
    redis_server.connected = False

    assert (await change(client)).status_code == 503

    redis_server.connected = True
    assert await can_log_in(client, PASSWORD)
