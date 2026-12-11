from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.domain.value_objects.identity_provider import IdentityProvider


@dataclass(frozen=True, slots=True)
class Account:
    """The candidate's login identity (BR-011, BR-016).

    A password, a Google link, a GitHub link, or any mix of them; never none (ADR 0007). An account created
    through a provider has no password until the candidate sets one through password recovery (BR-013).
    `github_id` is GitHub's numeric user id; outside the entity a provider account is identified by its id as
    text, the same for both providers (`linked_subject`).
    """

    id: UUID
    email: str
    password_hash: str | None
    email_verified_at: datetime | None
    created_at: datetime
    password_changed_at: datetime | None = None
    google_sub: str | None = None
    github_id: int | None = None

    def __post_init__(self) -> None:
        if self.password_hash is None and self.google_sub is None and self.github_id is None:
            raise ValueError("an account needs a password, a Google link or a GitHub link (BR-016)")

    @property
    def is_verified(self) -> bool:
        return self.email_verified_at is not None

    def linked_subject(self, provider: IdentityProvider) -> str | None:
        """The id of the provider account linked to this account, as text; None when there is no link."""
        match provider:
            case IdentityProvider.GOOGLE:
                return self.google_sub
            case IdentityProvider.GITHUB:
                return None if self.github_id is None else str(self.github_id)

    def accepts_session_from(self, started_at: datetime) -> bool:
        """BR-013: a session that started before the last password reset has ended."""
        return self.password_changed_at is None or started_at >= self.password_changed_at
