from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.domain.entities.account import Account
from src.domain.value_objects.identity_provider import IdentityProvider


class AccountRepository(Protocol):
    async def get_by_email(self, email: str) -> Account | None: ...

    async def get_by_id(self, account_id: UUID) -> Account | None: ...

    async def add(self, account: Account) -> bool:
        """Insert the account; False when the e-mail already exists (a concurrent sign-up won)."""
        ...

    async def mark_verified(self, account_id: UUID, at: datetime) -> None: ...

    async def set_password(
        self, account_id: UUID, password_hash: str, verified_at: datetime, changed_at: datetime
    ) -> None:
        """Store the new hash; sessions that started before `changed_at` end (BR-013)."""
        ...

    async def get_by_provider(self, provider: IdentityProvider, subject: str) -> Account | None:
        """The account linked to this provider account (BR-016); `subject` is the provider's id as text."""
        ...

    async def link_provider(
        self,
        account_id: UUID,
        provider: IdentityProvider,
        subject: str,
        *,
        verified_at: datetime,
        password_cleared_at: datetime | None,
    ) -> bool:
        """Link the provider account, only where the account has no link of that provider yet (BR-016).

        False, with nothing changed, when the account already has a link of that provider or the provider
        account is linked to another account: a link never moves. `verified_at` is stored as the e-mail's
        verification time; pass the current one when the account was already verified. With
        `password_cleared_at`, the password is removed and sessions that started before it end (BR-013).
        """
        ...
