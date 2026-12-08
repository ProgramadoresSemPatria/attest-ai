import secrets
from hashlib import sha256


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def new_token_family() -> str:
    return secrets.token_hex(16)


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"
