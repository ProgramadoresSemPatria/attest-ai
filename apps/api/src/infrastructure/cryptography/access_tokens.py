import hmac
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import UUID

import jwt

from src.application.ports.auth import AccessClaims
from src.utils.time import from_micros, to_micros, utc_now

_ALGORITHM = "HS256"
_TYPE = "access"


class JwtAccessTokens:
    """HS256 JWT with only the account id and the session start: no personal data in the payload.

    Signed with a key derived from SECRET_KEY, so the JWT never shares a key with the e-mail codes.
    `sid` is the session start in microseconds, compared with the account's last password reset.
    """

    def __init__(self, secret: bytes, ttl_seconds: int) -> None:
        self._key = hmac.new(secret, b"attest.ai access token", sha256).digest()
        self._ttl = timedelta(seconds=ttl_seconds)

    def issue(self, account_id: UUID, session_started_at: datetime) -> str:
        now = utc_now()
        claims = {
            "sub": str(account_id),
            "sid": to_micros(session_started_at),
            "typ": _TYPE,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(claims, self._key, algorithm=_ALGORITHM)

    def read(self, token: str) -> AccessClaims | None:
        try:
            # The algorithm is pinned: a token that names another one ("none", RS256) is refused.
            claims = jwt.decode(
                token, self._key, algorithms=[_ALGORITHM], options={"require": ["sub", "sid", "typ", "exp"]}
            )
            started = claims["sid"]
            if claims["typ"] != _TYPE or type(started) is not int:
                return None
            return AccessClaims(account_id=UUID(claims["sub"]), session_started_at=from_micros(started))
        except (jwt.InvalidTokenError, ValueError, OverflowError):
            return None
