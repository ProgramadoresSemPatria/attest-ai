from httpx import AsyncClient, Response

from tests.conftest import Outbox

PASSWORD = "Strong-pass-1"
NEW_PASSWORD = "Another-pass-2"
AUTH = "/api/v1/auth"
ACCESS = "attest_access"
REFRESH = "attest_refresh"


def creds(email: str, password: str = PASSWORD) -> dict[str, str]:
    return {"email": email, "password": password}


def error_code(response: Response) -> str:
    code: str = response.json()["error"]["code"]
    return code


async def create_verified_account(client: AsyncClient, outbox: Outbox, email: str) -> None:
    assert (await client.post(f"{AUTH}/sign-up", json=creds(email))).status_code == 202
    code = outbox.last_code("verify", email)
    response = await client.post(f"{AUTH}/verify-email", json={"email": email, "code": code})
    assert response.status_code == 200
    client.cookies.clear()
