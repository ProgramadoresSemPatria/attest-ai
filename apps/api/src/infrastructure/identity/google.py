import hmac
import logging
from typing import Final
from urllib.parse import urlencode

import httpx
import jwt

from src.application.ports.auth import ProviderIdentity
from src.domain.exceptions.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

AUTHORIZE_URL: Final = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL: Final = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a password)
ISSUERS: Final = ("https://accounts.google.com", "accounts.google.com")
TIMEOUT_SECONDS: Final = 10.0


class GoogleIdentityProvider:
    """Google OpenID Connect, authorization code with PKCE (BR-016, ADR 0007).

    The ID token comes straight from Google's token endpoint over TLS, to a client that authenticated with
    its secret, so its signature is not checked (OpenID Connect Core 3.1.3.7); `iss`, `aud`, `exp` and the
    nonce are. Only the scopes `openid email`: the account keeps the e-mail and Google's `sub`, nothing else.
    A failure is logged with the HTTP status or exception class only, never the code, a token or the e-mail.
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
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    async def fetch_identity(self, *, code: str, code_verifier: str, nonce: str) -> ProviderIdentity:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "redirect_uri": self._redirect_uri,
        }
        try:
            response = await self._http.post(TOKEN_URL, data=form, headers={"Accept": "application/json"})
        except httpx.HTTPError as err:
            logger.warning("Google token exchange failed: %s", type(err).__name__)
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED) from None
        if response.status_code != httpx.codes.OK:
            logger.warning("Google token exchange refused: HTTP %s", response.status_code)
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        claims = self._read_id_token(response)
        if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject:
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
        email = claims.get("email")
        verified = claims.get("email_verified") in (True, "true")
        return ProviderIdentity(
            subject=subject, verified_email=email if verified and isinstance(email, str) and email else None
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def _read_id_token(self, response: httpx.Response) -> dict[str, object]:
        try:
            body: object = response.json()
            id_token = body.get("id_token") if isinstance(body, dict) else None
            if not isinstance(id_token, str):
                raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED)
            claims: dict[str, object] = jwt.decode(
                id_token,
                options={
                    "verify_signature": False,
                    "verify_aud": True,
                    "verify_iss": True,
                    "verify_exp": True,
                    "require": ["iss", "aud", "exp", "sub"],
                },
                audience=self._client_id,
                issuer=ISSUERS,
            )
        except (ValueError, AttributeError, jwt.InvalidTokenError) as err:
            logger.warning("Google ID token refused: %s", type(err).__name__)
            raise AppError(ErrorCode.PROVIDER_LOGIN_FAILED) from None
        return claims
