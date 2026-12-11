from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import InstrumentedAttribute

from src.domain.entities.account import Account
from src.domain.value_objects.identity_provider import IdentityProvider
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

    async def get_by_provider(self, provider: IdentityProvider, subject: str) -> Account | None:
        value = _link_value(provider, subject)
        if value is None:
            return None
        async with self._sessions() as session:
            row = await session.scalar(select(AccountRow).where(_link_column(provider) == value))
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
                        google_sub=account.google_sub,
                        github_id=account.github_id,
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

    async def link_provider(
        self,
        account_id: UUID,
        provider: IdentityProvider,
        subject: str,
        *,
        verified_at: datetime,
        password_cleared_at: datetime | None,
    ) -> bool:
        value = _link_value(provider, subject)
        if value is None:
            return False
        column = _link_column(provider)
        values: dict[str, object] = {column.key: value, "email_verified_at": verified_at}
        if password_cleared_at is not None:
            values |= {"password_hash": None, "password_changed_at": password_cleared_at}
        try:
            async with self._sessions.begin() as session:
                result = cast(
                    CursorResult[tuple[()]],
                    await session.execute(
                        update(AccountRow).where(AccountRow.id == account_id, column.is_(None)).values(values)
                    ),
                )
        except IntegrityError:
            return False
        return result.rowcount == 1


def _link_column(
    provider: IdentityProvider,
) -> InstrumentedAttribute[str | None] | InstrumentedAttribute[int | None]:
    match provider:
        case IdentityProvider.GOOGLE:
            return AccountRow.google_sub
        case IdentityProvider.GITHUB:
            return AccountRow.github_id


def _link_value(provider: IdentityProvider, subject: str) -> str | int | None:
    """The column's value for `subject`; None when it cannot be a valid id of that provider."""
    match provider:
        case IdentityProvider.GOOGLE:
            return subject if 0 < len(subject) <= 255 else None
        case IdentityProvider.GITHUB:
            return int(subject) if subject.isascii() and subject.isdigit() and len(subject) <= 18 else None


def _to_entity(row: AccountRow) -> Account:
    return Account(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        email_verified_at=as_utc(row.email_verified_at) if row.email_verified_at else None,
        created_at=as_utc(row.created_at),
        password_changed_at=as_utc(row.password_changed_at) if row.password_changed_at else None,
        google_sub=row.google_sub,
        github_id=row.github_id,
    )
