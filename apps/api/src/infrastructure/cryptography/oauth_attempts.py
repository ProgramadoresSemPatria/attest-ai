import hmac
from datetime import timedelta
from hashlib import sha256

import jwt

from src.application.ports.auth import OAuthAttempt
from src.domain.value_objects.identity_provider import IdentityProvider
from src.utils.time import utc_now

_ALGORITHM = "HS256"
_TYPE = "oauth"


class JwtOAuthAttemptSealer:
    """The provider login attempt as an HS256 JWT in an HttpOnly cookie (ADR 0007).

    Signed with its own key derived from SECRET_KEY, so an access token can never pass for an attempt or the
    other way round. It holds the PKCE verifier and the nonce, which are useless without the provider's
    single-use code, and it expires after `ttl_seconds`.
    """

    def __init__(self, secret: bytes, ttl_seconds: int) -> None:
        self._key = hmac.new(secret, b"attest.ai oauth attempt", sha256).digest()
        self._ttl = timedelta(seconds=ttl_seconds)

    def seal(self, attempt: OAuthAttempt) -> str:
        now = utc_now()
        claims = {
            "prv": attempt.provider.value,
            "st": attempt.state,
            "cv": attempt.code_verifier,
            "nn": attempt.nonce,
            "typ": _TYPE,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(claims, self._key, algorithm=_ALGORITHM)

    def open(self, sealed: str) -> OAuthAttempt | None:
        try:
            # The algorithm is pinned: a token that names another one ("none", RS256) is refused.
            claims = jwt.decode(
                sealed,
                self._key,
                algorithms=[_ALGORITHM],
                options={"require": ["prv", "st", "cv", "nn", "typ", "exp"]},
            )
            if claims["typ"] != _TYPE:
                return None
            fields = (claims["st"], claims["cv"], claims["nn"])
            if not all(isinstance(value, str) and value for value in fields):
                return None
            return OAuthAttempt(
                provider=IdentityProvider(claims["prv"]),
                state=claims["st"],
                code_verifier=claims["cv"],
                nonce=claims["nn"],
            )
        except jwt.InvalidTokenError, ValueError:
            return None
