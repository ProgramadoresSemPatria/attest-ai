import logging
from typing import Final
from urllib.parse import urlencode

import httpx

from src.application.ports.auth import ProviderIdentity
from src.domain.exceptions.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

AUTHORIZE_URL: Final = "https://github.com/login/oauth/authorize"
TOKEN_URL: Final = "https://github.com/login/oauth/access_token"  # noqa: S105 (a URL, not a password)
API_URL: Final = "https://api.github.com"
TIMEOUT_SECONDS: Final = 10.0


class GitHubIdentityProvider:
    """GitHub OAuth 2, authorization code with PKCE (BR-016, ADR 0007).

    GitHub is not OpenID Connect: the id comes from `GET /user` and the e-mail from `GET /user/emails`, where
    only the primary e-mail counts, and only when GitHub marks it verified. The scope is `user:email`; the
    access token is used for those two reads and then dropped. A failure is logged with the HTTP status or
    exception class only, never the code, the token or the e-mail.
    """

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._http = httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport)

    def authorize_url(self, *, state: str, code_challenge: str, nonce: str) -> str:
        # GitHub has no ID token, so the nonce has nothing to bind; state and PKCE protect the flow.
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "scope": "user:email",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def fetch_identity(self, *, code: str, code_verifier: str, nonce: str) -> ProviderIdentity:
        token = await self._exchange(code, code_verifier)
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        user = await self._get(f"{API_URL}/user", headers)
        emails = await self._get(f"{API_URL}/user/emails", headers)
        user_id = user.get("id") if isinstance(user, dict) else None
        if type(user_id) is not int or user_id <= 0:
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        return ProviderIdentity(subject=str(user_id), verified_email=_primary_verified(emails))

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _exchange(self, code: str, code_verifier: str) -> str:
        form = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": self._redirect_uri,
        }
        body = await self._call("POST", TOKEN_URL, {"Accept": "application/json"}, form)
        # GitHub answers 200 with an `error` field when it refuses the code.
        token = body.get("access_token") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            logger.warning("GitHub token exchange refused")
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        return token

    async def _get(self, url: str, headers: dict[str, str]) -> object:
        return await self._call("GET", url, headers, None)

    async def _call(
        self, method: str, url: str, headers: dict[str, str], form: dict[str, str] | None
    ) -> object:
        try:
            response = await self._http.request(method, url, headers=headers, data=form)
        except httpx.HTTPError as err:
            logger.warning("GitHub call failed: %s", type(err).__name__)
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED) from None
        if response.status_code != httpx.codes.OK:
            logger.warning("GitHub call refused: HTTP %s", response.status_code)
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        try:
            return response.json()
        except ValueError:
            logger.warning("GitHub answered something that is not JSON")
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED) from None


def _primary_verified(emails: object) -> str | None:
    if not isinstance(emails, list):
        return None
    for entry in emails:
        if isinstance(entry, dict) and entry.get("primary") is True and entry.get("verified") is True:
            email = entry.get("email")
            return email if isinstance(email, str) and email else None
    return None
