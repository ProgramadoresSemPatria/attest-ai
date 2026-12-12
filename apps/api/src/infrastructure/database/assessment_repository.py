from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.dto.assessment import StoredAssessment
from src.application.dto.challenge import GeneratedChallenge
from src.domain.policies.assessment_start import PastAssessment
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.infrastructure.database.models import AssessmentRow
from src.utils.time import as_utc

_CHALLENGE = TypeAdapter(GeneratedChallenge)
_FINISHED = [status.value for status in AssessmentStatus if status.is_finished]


class SqlAssessmentRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def history(self, account_id: UUID) -> list[PastAssessment]:
        columns = select(AssessmentRow.id, AssessmentRow.track, AssessmentRow.status, AssessmentRow.ended_at)
        async with self._sessions() as session:
            rows = (await session.execute(columns.where(AssessmentRow.account_id == account_id))).all()
        return [
            PastAssessment(
                id=row.id,
                track=Track(row.track),
                status=AssessmentStatus(row.status),
                ended_at=_utc(row.ended_at),
            )
            for row in rows
        ]

    async def reserve(
        self, assessment_id: UUID, account_id: UUID, track: Track, started_at: datetime
    ) -> bool:
        try:
            async with self._sessions.begin() as session:
                session.add(
                    AssessmentRow(
                        id=assessment_id,
                        account_id=account_id,
                        track=track.value,
                        status=AssessmentStatus.GENERATING.value,
                        started_at=started_at,
                    )
                )
        except IntegrityError:
            return False
        return True

    async def show_challenge(
        self, assessment_id: UUID, challenge: GeneratedChallenge, deadline: datetime
    ) -> bool:
        stored: dict[str, object] = _CHALLENGE.dump_python(challenge, mode="json")
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AssessmentRow)
                    .where(
                        AssessmentRow.id == assessment_id,
                        AssessmentRow.status == AssessmentStatus.GENERATING.value,
                    )
                    .values(status=AssessmentStatus.IN_PROGRESS.value, challenge=stored, deadline=deadline)
                ),
            )
        return result.rowcount == 1

    async def discard(self, assessment_id: UUID) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AssessmentRow).where(
                    AssessmentRow.id == assessment_id,
                    AssessmentRow.status == AssessmentStatus.GENERATING.value,
                )
            )

    async def close_stale(
        self, account_id: UUID, *, generating_before: datetime, overdue_before: datetime
    ) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                delete(AssessmentRow).where(
                    AssessmentRow.account_id == account_id,
                    AssessmentRow.status == AssessmentStatus.GENERATING.value,
                    AssessmentRow.started_at < generating_before,
                )
            )
            # Ended when its time ended, not when this was noticed: the waiting period counts from there.
            await session.execute(
                update(AssessmentRow)
                .where(
                    AssessmentRow.account_id == account_id,
                    AssessmentRow.status == AssessmentStatus.IN_PROGRESS.value,
                    AssessmentRow.deadline < overdue_before,
                )
                .values(status=AssessmentStatus.NOT_PASSED.value, ended_at=AssessmentRow.deadline)
            )

    async def get_owned(self, assessment_id: UUID, account_id: UUID) -> StoredAssessment | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(AssessmentRow).where(
                    AssessmentRow.id == assessment_id, AssessmentRow.account_id == account_id
                )
            )
        return _to_dto(row) if row else None

    async def abandon(self, assessment_id: UUID, account_id: UUID, at: datetime) -> bool:
        async with self._sessions.begin() as session:
            result = cast(
                CursorResult[tuple[()]],
                await session.execute(
                    update(AssessmentRow)
                    .where(
                        AssessmentRow.id == assessment_id,
                        AssessmentRow.account_id == account_id,
                        AssessmentRow.status.not_in(_FINISHED),
                    )
                    .values(status=AssessmentStatus.ABANDONED.value, ended_at=at)
                ),
            )
        return result.rowcount == 1


def _utc(value: datetime | None) -> datetime | None:
    return as_utc(value) if value else None


def _to_dto(row: AssessmentRow) -> StoredAssessment:
    return StoredAssessment(
        id=row.id,
        track=Track(row.track),
        status=AssessmentStatus(row.status),
        started_at=as_utc(row.started_at),
        deadline=_utc(row.deadline),
        ended_at=_utc(row.ended_at),
        challenge=None if row.challenge is None else _CHALLENGE.validate_python(row.challenge),
    )
