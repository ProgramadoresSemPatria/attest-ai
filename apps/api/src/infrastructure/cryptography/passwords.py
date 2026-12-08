import anyio
import bcrypt


class BcryptPasswordHasher:
    """bcrypt runs in a worker thread: each call takes ~0.25 s of CPU at the default cost."""

    def __init__(self, rounds: int = 12) -> None:
        self._rounds = rounds
        # Compared against when the e-mail is unknown, so login takes the same time either way.
        self._dummy_hash = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt(rounds))

    async def hash(self, password: str) -> str:
        hashed = await anyio.to_thread.run_sync(self._hash, password.encode())
        return hashed.decode()

    async def verify(self, password: str, password_hash: str | None) -> bool:
        target = password_hash.encode() if password_hash else self._dummy_hash
        matches = await anyio.to_thread.run_sync(_check, password.encode(), target)
        return matches and password_hash is not None

    def _hash(self, password: bytes) -> bytes:
        return bcrypt.hashpw(password, bcrypt.gensalt(self._rounds))


def _check(password: bytes, password_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(password, password_hash)
    except ValueError:  # over 72 bytes or a malformed hash
        return False
