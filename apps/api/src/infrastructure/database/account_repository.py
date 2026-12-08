from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.account import Account
from src.infrastructure.database.models import AccountRow
from src.utils.time import as_utc


class SqlAccountRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_by_email(self, email: str) -> Account | None:
        async with self._sessions() as session:
            row = await session.scalar(select(AccountRow).where(AccountRow.email == email))
        return _to_entity(row) if row else None

    async def get_by_id(self, account_id: UUID) -> Account | None:
        async with self._sessions() as session:
            row = await session.get(AccountRow, account_id)
        return _to_entity(row) if row else None

    async def add(self, account: Account) -> bool:
        try:
            async with self._sessions.begin() as session:
                session.add(
                    AccountRow(
                        id=account.id,
                        email=account.email,
                        password_hash=account.password_hash,
                        email_verified_at=account.email_verified_at,
                        created_at=account.created_at,
                        password_changed_at=account.password_changed_at,
                    )
                )
        except IntegrityError:
            return False
        return True

    async def mark_verified(self, account_id: UUID, at: datetime) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(AccountRow).where(AccountRow.id == account_id).values(email_verified_at=at)
            )

    async def set_password(
        self, account_id: UUID, password_hash: str, verified_at: datetime, changed_at: datetime
    ) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(AccountRow)
                .where(AccountRow.id == account_id)
                .values(
                    password_hash=password_hash, email_verified_at=verified_at, password_changed_at=changed_at
                )
            )


def _to_entity(row: AccountRow) -> Account:
    return Account(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        email_verified_at=as_utc(row.email_verified_at) if row.email_verified_at else None,
        created_at=as_utc(row.created_at),
        password_changed_at=as_utc(row.password_changed_at) if row.password_changed_at else None,
    )
