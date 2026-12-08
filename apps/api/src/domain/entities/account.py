from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Account:
    """The candidate's login identity (BR-011)."""

    id: UUID
    email: str
    password_hash: str
    email_verified_at: datetime | None
    created_at: datetime
    password_changed_at: datetime | None = None

    @property
    def is_verified(self) -> bool:
        return self.email_verified_at is not None

    def accepts_session_from(self, started_at: datetime) -> bool:
        """BR-013: a session that started before the last password reset has ended."""
        return self.password_changed_at is None or started_at >= self.password_changed_at
