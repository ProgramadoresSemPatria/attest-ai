"""BR-013: password recovery."""

import pytest
from httpx import AsyncClient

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


async def test_br013_unknown_email_gets_same_answer_and_nothing_is_sent(
    client: AsyncClient, outbox: Outbox
) -> None:
    await create_verified_account(client, outbox, EMAIL)
    sent_before = len(outbox.sent)

    known = await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    unknown = await client.post(f"{AUTH}/forgot-password", json={"email": "nobody@example.com"})

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert [kind for kind, _, _ in outbox.sent[sent_before:]] == ["reset"]


async def test_br013_reset_swaps_the_password_and_ends_old_sessions(
    client: AsyncClient, outbox: Outbox
) -> None:
    await create_verified_account(client, outbox, EMAIL)
    await client.post(f"{AUTH}/login", json=creds(EMAIL))
    old_access, old_refresh = client.cookies[ACCESS], client.cookies[REFRESH]
    await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    code = outbox.last_code("reset", EMAIL)

    response = await client.post(
        f"{AUTH}/reset-password", json={"email": EMAIL, "code": code, "newPassword": NEW_PASSWORD}
    )

    assert response.status_code == 200
    client.cookies.set(ACCESS, old_access)
    assert (await client.get(f"{AUTH}/session")).status_code == 401
    client.cookies.set(REFRESH, old_refresh, path="/api")
    assert (await client.post(f"{AUTH}/refresh")).status_code == 401
    client.cookies.clear()
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL, PASSWORD))).status_code == 401
    assert (await client.post(f"{AUTH}/login", json=creds(EMAIL, NEW_PASSWORD))).status_code == 200
    # A session opened after the reset is not caught by it.
    assert (await client.get(f"{AUTH}/session")).status_code == 200
    assert (await client.post(f"{AUTH}/refresh")).status_code == 200


async def test_br013_code_works_only_once(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    body = {"email": EMAIL, "code": outbox.last_code("reset", EMAIL), "newPassword": NEW_PASSWORD}

    assert (await client.post(f"{AUTH}/reset-password", json=body)).status_code == 200
    again = await client.post(f"{AUTH}/reset-password", json={**body, "newPassword": "Third-pass-3"})

    assert again.status_code == 400
    assert error_code(again) == "INVALID_CODE"


async def test_br013_sixth_reset_request_in_an_hour_is_refused(client: AsyncClient) -> None:
    for _ in range(5):
        assert (await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})).status_code == 202

    response = await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})

    assert response.status_code == 429


async def test_br013_weak_new_password_is_refused(client: AsyncClient, outbox: Outbox) -> None:
    await create_verified_account(client, outbox, EMAIL)
    await client.post(f"{AUTH}/forgot-password", json={"email": EMAIL})
    code = outbox.last_code("reset", EMAIL)

    response = await client.post(
        f"{AUTH}/reset-password", json={"email": EMAIL, "code": code, "newPassword": "weakpass"}
    )

    assert error_code(response) == "WEAK_PASSWORD"
