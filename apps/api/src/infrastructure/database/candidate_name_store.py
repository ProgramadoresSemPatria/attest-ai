"""The candidate's name on the `accounts` row (`CandidateNameStore`, `CandidateNameReader`).

Every query is keyed by the account id it is given: no query lists or searches names. Nothing here logs.
"""

from typing import cast
from uuid import UUID

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.database.models import AccountRow


class SqlCandidateNameStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_name(self, account_id: UUID) -> str | None:
        async with self._sessions() as session:
            name: str | None = await session.scalar(
                select(AccountRow.name).where(AccountRow.id == account_id)
            )
            return name

    async def set_name(self, account_id: UUID, name: str) -> bool:
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AccountRow).where(AccountRow.id == account_id).values(name=name)
                ),
            )
        return result.rowcount == 1
