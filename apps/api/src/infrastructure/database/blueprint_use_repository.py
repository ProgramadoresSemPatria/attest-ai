from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.database.models import AssessmentRow, ChallengePartRow


class SqlBlueprintUseRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def seen_counts(self, account_id: UUID) -> Mapping[str, int]:
        query = (
            select(ChallengePartRow.blueprint_id, func.count())
            .join(AssessmentRow, AssessmentRow.id == ChallengePartRow.assessment_id)
            .where(AssessmentRow.account_id == account_id)
            .group_by(ChallengePartRow.blueprint_id)
        )
        async with self._sessions() as session:
            rows = await session.execute(query)
        return {blueprint_id: count for blueprint_id, count in rows}
