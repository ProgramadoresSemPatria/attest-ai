"""BR-011: candidate account with a verified e-mail."""

import pytest
from httpx import AsyncClient

from tests.conftest import Outbox
from tests.support import AUTH, PASSWORD, creds, error_code

pytestmark = pytest.mark.anyio

EMAIL = "ana@example.com"


async def test_br011_sign_up_then_code_logs_in(client: AsyncClient, outbox: Outbox) -> None:
    assert (await client.post(f"{AUTH}/sign-up", json=creds("Ana@Example.com"))).status_code == 202
    code = outbox.last_code("verify", EMAIL)

    response = await client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": code})

    assert response.status_code == 200
    assert response.json()["emailVerified"] is True
    me = await client.get(f"{AUTH}/session")
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL


async def test_br011_login_before_verifying_is_refused(client: AsyncClient) -> None:
    await client.post(f"{AUTH}/sign-up", json=creds(EMAIL))

    response = await client.post(f"{AUTH}/login", json=creds(EMAIL))

    assert response.status_code == 403
    assert error_code(response) == "EMAIL_NOT_VERIFIED"


async def test_br011_existing_email_gets_same_answer_and_a_notice(
    client: AsyncClient, outbox: Outbox
) -> None:
    first = await client.post(f"{AUTH}/sign-up", json=creds(EMAIL))
    second = await client.post(f"{AUTH}/sign-up", json=creds(EMAIL, "Other-pass-9"))

    assert (first.status_code, first.json()) == (second.status_code, second.json())
    assert outbox.kinds(EMAIL) == ["verify", "exists"]


@pytest.mark.parametrize("password", ["Sh1!", "no-upper-1", "NoDigit-here", "Aa1!" + "a" * 69])
async def test_br011_weak_password_is_refused(client: AsyncClient, outbox: Outbox, password: str) -> None:
    response = await client.post(f"{AUTH}/sign-up", json=creds(EMAIL, password))

    assert response.status_code == 422
    assert error_code(response) == "WEAK_PASSWORD"
    assert outbox.sent == []


async def test_br011_validation_errors_do_not_echo_the_password(client: AsyncClient) -> None:
    response = await client.post(f"{AUTH}/sign-up", json={"email": "not-an-email", "password": PASSWORD})

    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert response.json()["error"]["fields"] == ["email"]


async def test_br011_sixth_code_try_is_refused_even_with_the_right_code(
    client: AsyncClient, outbox: Outbox
) -> None:
    await client.post(f"{AUTH}/sign-up", json=creds(EMAIL))
    code = outbox.last_code("verify", EMAIL)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        response = await client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": wrong})
        assert error_code(response) == "INVALID_CODE"

    response = await client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": code})

    assert response.status_code == 429


async def test_br011_expired_code_is_refused(client: AsyncClient, outbox: Outbox) -> None:
    await client.post(f"{AUTH}/sign-up", json=creds(EMAIL))
    code = outbox.last_code("verify", EMAIL)
    redis = client._transport.app.state.auth._codes._redis  # type: ignore[attr-defined]
    await redis.delete(f"code:verify_email:{EMAIL}")  # what the 15-minute TTL does

    response = await client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": code})

    assert error_code(response) == "INVALID_CODE"


async def test_br011_resend_sends_a_new_code_only_to_unverified_accounts(
    client: AsyncClient, outbox: Outbox
) -> None:
    await client.post(f"{AUTH}/sign-up", json=creds(EMAIL))
    unknown = await client.post(f"{AUTH}/resend-verification", json={"email": "nobody@example.com"})
    known = await client.post(f"{AUTH}/resend-verification", json={"email": EMAIL})

    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert outbox.kinds(EMAIL) == ["verify", "verify"]
    assert outbox.kinds("nobody@example.com") == []
