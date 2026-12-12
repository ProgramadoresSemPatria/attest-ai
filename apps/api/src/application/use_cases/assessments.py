"""Start, open and abandon an assessment (BR-001, BR-002, BR-014, BR-017).

No job watches the clock: what is overdue is closed at the start of each call, before anything is decided.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from src.application.dto.assessment import StoredAssessment
from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.assessment_repository import AssessmentRepository
from src.application.ports.challenge import ChallengeGenerator
from src.application.ports.execution import CodeExecutor, ExecutionBusy, SqlExecutor
from src.application.services.part_tests import VisiblePartRun, run_visible_part_tests
from src.application.services.sql_part_tests import ChallengeDefect
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_start import AVAILABLE_TRACKS, check_start
from src.domain.policies.challenge_time import GENERATION_LIMIT, deadline_for, overdue_before
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.utils.time import utc_now


class AssessmentUseCases:
    def __init__(
        self,
        assessments: AssessmentRepository,
        *,
        wait: timedelta,
        challenge_minutes: int,
        open_tracks: frozenset[Track] = AVAILABLE_TRACKS,
        verify: Callable[[GeneratedChallenge], Awaitable[None]] | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._assessments = assessments
        self._open_tracks = open_tracks
        self._verify = verify
        self._wait = wait
        self._challenge_minutes = challenge_minutes
        self._clock = clock

    async def start(
        self,
        account_id: UUID,
        track: Track,
        *,
        generator: ChallengeGenerator,
        admit: Callable[[], Awaitable[None]],
    ) -> StoredAssessment:
        """Reserve the assessment, generate its challenge and store it, with the time running from then.

        `admit` counts the start toward the per-IP limit (BR-010) and raises over it: called only once the
        account may start, so a refusal by BR-014 spends nothing. The reservation comes before the AI call,
        so two starts at once never generate two challenges; a failed generation gives it back.
        """
        await self._check_start(account_id, track)
        await admit()
        assessment_id = uuid4()
        if not await self._assessments.reserve(assessment_id, account_id, track, self._clock()):
            # Another start won between the check and the insert: the check now names it.
            await self._check_start(account_id, track)
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE)  # it is already gone: the candidate tries again
        try:
            challenge = await generator.generate_challenge(track, assessment_id=str(assessment_id))
            if self._verify is not None:
                await self._verify(challenge)
            deadline = deadline_for(self._clock(), minutes=self._challenge_minutes)
            shown = await self._assessments.show_challenge(assessment_id, challenge, deadline)
        except ChallengeDefect, ExecutionBusy:
            await self._assessments.discard(assessment_id)
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from None
        except BaseException:  # a cancelled request too: the account must not stay locked
            await self._assessments.discard(assessment_id)
            raise
        if not shown:  # abandoned, or discarded as stuck, while generating
            raise AppError(ErrorCode.ASSESSMENT_FINISHED)
        return await self._owned(assessment_id, account_id)

    async def get(self, account_id: UUID, assessment_id: UUID) -> StoredAssessment:
        await self._close_stale(account_id)
        return await self._owned(assessment_id, account_id)

    async def abandon(self, account_id: UUID, assessment_id: UUID) -> StoredAssessment:
        """End the assessment as not passed. Abandoning again answers the same; any other end is refused."""
        await self._close_stale(account_id)
        await self._assessments.abandon(assessment_id, account_id, self._clock())
        assessment = await self._owned(assessment_id, account_id)
        if assessment.status is not AssessmentStatus.ABANDONED:
            raise AppError(ErrorCode.ASSESSMENT_FINISHED)
        return assessment

    async def execute(
        self,
        account_id: UUID,
        assessment_id: UUID,
        part_number: int,
        code: str,
        *,
        sql: SqlExecutor,
        sandbox: CodeExecutor | None,
        admit: Callable[[], Awaitable[None]],
    ) -> VisiblePartRun:
        """Run `code` against the visible data or tests of one part while the challenge is in progress."""
        await self._close_stale(account_id)
        assessment = await self._owned(assessment_id, account_id)
        if assessment.status is not AssessmentStatus.IN_PROGRESS or assessment.challenge is None:
            raise AppError(ErrorCode.ASSESSMENT_FINISHED)
        if not 1 <= part_number <= len(assessment.challenge.parts):
            raise AppError(ErrorCode.VALIDATION_ERROR)
        await admit()
        try:
            return await run_visible_part_tests(
                sql, sandbox, assessment.challenge.parts[part_number - 1], code
            )
        except ChallengeDefect, ExecutionBusy:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from None

    async def _check_start(self, account_id: UUID, track: Track) -> None:
        await self._close_stale(account_id)
        history = await self._assessments.history(account_id)
        check_start(track, history, now=self._clock(), wait=self._wait, open_tracks=self._open_tracks)

    async def _close_stale(self, account_id: UUID) -> None:
        now = self._clock()
        await self._assessments.close_stale(
            account_id, generating_before=now - GENERATION_LIMIT, overdue_before=overdue_before(now=now)
        )

    async def _owned(self, assessment_id: UUID, account_id: UUID) -> StoredAssessment:
        assessment = await self._assessments.get_owned(assessment_id, account_id)
        if assessment is None:
            raise AppError(ErrorCode.NOT_FOUND)
        return assessment
