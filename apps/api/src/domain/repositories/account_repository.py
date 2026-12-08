from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.domain.entities.account import Account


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
