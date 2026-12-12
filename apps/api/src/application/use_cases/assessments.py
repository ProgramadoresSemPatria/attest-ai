"""An assessment from start to feedback (BR-001 to BR-007, BR-014, BR-015, BR-017 to BR-019).

No job watches the clock: what is overdue is closed at the start of each call, before anything is decided.

After the challenge, each step reads the stored assessment and does only what is missing, so every request is
idempotent and every AI failure is resumable:

- `submit`: until 30 s after the deadline (BR-017). Every answered part's tests run at once; an unanswered
  part (blank, or the starter code) passes none. A test that could not be decided answers 503 and stores
  nothing. With no part answered the assessment ends as not passed, with no interview (BR-006).
- `advance`: the next question, by the AI or, when none answers, a prepared question of an answered part
  (BR-006); after the last answer, the grade. The number of questions is fixed by the answered parts.
- The grade: the AI proposes reasoning and Independence, `grade()` adds the hidden tests and decides; the
  assessment ends with it, passed or not passed (BR-007). With no AI it stays pending and is tried again
  each time the candidate opens it (BR-018).
- `feedback`: after the grade, written once (BR-015).

Running the tests and every AI step take the assessment's step lease first: of two concurrent requests, one
does the work and the other is refused with `step_running` (retryable), so a solution never runs twice and
nothing is graded twice. The route opens the AI operation that bounds the AI steps; the tests run outside it.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from src.application.dto.assessment import (
    AssessmentSummary,
    QuestionSource,
    StoredAssessment,
    StoredTurn,
    Submission,
)
from src.application.dto.challenge import GeneratedChallenge
from src.application.dto.evaluation import TelemetryEvidence
from src.application.ports.ai import AiUnavailable
from src.application.ports.assessment_repository import AssessmentRepository
from src.application.ports.challenge import ChallengeGenerator
from src.application.ports.execution import CodeExecutor, ExecutionBusy, SqlExecutor
from src.application.services.assessment_progress import (
    answer_key,
    evaluation_evidence,
    next_prepared,
    run_submission,
)
from src.application.services.feedback import CandidateFeedback
from src.application.services.part_tests import VisiblePartRun, run_visible_part_tests
from src.application.services.sql_part_tests import ChallengeDefect
from src.application.services.submission_document import answered_codes, locate
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.domain.entities.report import Report
from src.domain.exceptions.assessment import StepConflict, step_conflict
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_start import AVAILABLE_TRACKS, check_start
from src.domain.policies.challenge_time import GENERATION_LIMIT, deadline_for, overdue_before
from src.domain.policies.score import grade
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.report_scores import ReportScores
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
        evaluation: AssessmentEvaluation | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        """`evaluation` is None without an AI provider: questions are then prepared ones and grading waits
        (BR-018)."""
        self._assessments = assessments
        self._evaluation = evaluation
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
        """The assessment; a pending one is graded first when an AI answers now (BR-018)."""
        await self._close_stale(account_id)
        assessment = await self._owned(assessment_id, account_id)
        if assessment.status is AssessmentStatus.PENDING:
            assessment = await self._step(assessment, _needs_grade, self._try_grade)
        return assessment

    async def overview(self, account_id: UUID) -> AccountAssessments:
        """The account's assessments, newest first, and whether each track may start now, from the same
        `check_start` that `start` applies (BR-001, BR-014). Overdue ones are closed first."""
        await self._close_stale(account_id)
        summaries = await self._assessments.summaries(account_id)
        history = await self._assessments.history(account_id)
        now = self._clock()
        tracks: list[TrackAvailability] = []
        for track in Track:
            try:
                check_start(track, history, now=now, wait=self._wait, open_tracks=self._open_tracks)
            except AppError as refused:
                tracks.append(_availability(track, refused))
            else:
                tracks.append(TrackAvailability(track=track, availability=Availability.OPEN))
        return AccountAssessments(
            current=next((item for item in summaries if not item.status.is_finished), None),
            history=tuple(item for item in summaries if item.status.is_finished),
            tracks=tuple(tracks),
        )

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

    async def submit(
        self,
        account_id: UUID,
        assessment_id: UUID,
        codes: tuple[str, ...],
        telemetry: TelemetryEvidence | None,
        *,
        sql: SqlExecutor,
        sandbox: CodeExecutor | None,
        executions: Callable[[], Awaitable[int]],
    ) -> StoredAssessment:
        """Store the solution, one code per part in the challenge's order, with the server's test results.

        `executions` reads how many times the assessment executed code before (BR-019): it never counts the
        submission, and its limit never blocks it. The same codes sent again answer what is stored.
        """
        await self._close_stale(account_id)
        assessment = await self._owned(assessment_id, account_id)
        if assessment.submission is None:
            if assessment.status is not AssessmentStatus.IN_PROGRESS or assessment.challenge is None:
                raise AppError(ErrorCode.ASSESSMENT_FINISHED)
            if len(codes) != len(assessment.challenge.parts):
                raise AppError(ErrorCode.VALIDATION_ERROR)

            async def run(current: StoredAssessment) -> None:
                challenge = current.challenge
                if challenge is None:
                    return
                try:
                    parts = await run_submission(sql, sandbox, challenge, codes)
                except ChallengeDefect, ExecutionBusy:
                    raise AppError(ErrorCode.SERVICE_UNAVAILABLE) from None
                submission = Submission(
                    parts=parts,
                    telemetry=telemetry,
                    executions=await executions(),
                    submitted_at=self._clock(),
                )
                ended_at = None if submission.answered_parts else submission.submitted_at
                await self._assessments.record_submission(current.id, submission, ended_at=ended_at)

            assessment = await self._step(assessment, _needs_submission, run)
        if assessment.submission is None:  # ended while the tests ran: overdue or abandoned
            raise AppError(ErrorCode.ASSESSMENT_FINISHED)
        if assessment.submission.codes != codes:
            raise step_conflict(StepConflict.ALREADY_SUBMITTED)
        return assessment

    async def advance(
        self, account_id: UUID, assessment_id: UUID
    ) -> tuple[StoredAssessment, StoredTurn | None]:
        """Resume the interview: the open question, asking the next one when none is open, or None once the
        interview has ended (then the grade is tried, BR-018)."""
        assessment = await self._owned(assessment_id, account_id)
        if assessment.submission is None:
            raise step_conflict(StepConflict.NOT_SUBMITTED)
        return await self._advance(assessment)

    async def respond(
        self, account_id: UUID, assessment_id: UUID, position: int, answer: str
    ) -> tuple[StoredAssessment, StoredTurn | None]:
        """Store the answer to the open question once, then the next question or the grade (BR-006).

        The same answer sent again resumes; another answer to an answered question is refused.
        """
        assessment = await self._owned(assessment_id, account_id)
        if assessment.submission is None:
            raise step_conflict(StepConflict.NOT_SUBMITTED)
        stored = next((turn for turn in assessment.turns if turn.position == position), None)
        if stored is not None and stored.answer is not None:
            if stored.answer != answer:
                raise step_conflict(StepConflict.NOT_THE_OPEN_TURN)
        elif assessment.status is AssessmentStatus.ABANDONED:
            raise AppError(ErrorCode.ASSESSMENT_FINISHED)
        elif assessment.interview_ended_at is not None or position > assessment.questions_due:
            raise AppError(ErrorCode.INTERVIEW_OVER)
        elif stored is None or assessment.status is not AssessmentStatus.INTERVIEWING:
            raise step_conflict(StepConflict.NOT_THE_OPEN_TURN)
        else:
            await self._assessments.record_answer(assessment.id, position, answer, self._clock())
            assessment = await self._owned(assessment_id, account_id)
            if next(turn for turn in assessment.turns if turn.position == position).answer != answer:
                raise step_conflict(StepConflict.NOT_THE_OPEN_TURN)  # a concurrent answer won
        return await self._advance(assessment)

    async def report(self, account_id: UUID, assessment_id: UUID) -> Report:
        """The stored grade; a pending assessment is graded now, or answers 503 while no AI can (BR-018)."""
        await self._close_stale(account_id)
        assessment = await self._owned(assessment_id, account_id)
        if assessment.report is not None:
            return assessment.report
        if assessment.status is AssessmentStatus.PENDING:
            assessment = await self._step(assessment, _needs_grade, self._grade)
            if assessment.report is not None:
                return assessment.report
        if assessment.status in _INTERVIEW_STEPS:
            raise step_conflict(StepConflict.INTERVIEW_NOT_FINISHED)
        raise step_conflict(StepConflict.REPORT_MISSING)

    async def feedback(self, account_id: UUID, assessment_id: UUID) -> CandidateFeedback:
        """The private feedback of a graded assessment, written once (BR-015); 503 while no AI answers."""
        assessment = await self._owned(assessment_id, account_id)
        if assessment.feedback is not None:
            return assessment.feedback
        if assessment.report is None:
            raise step_conflict(StepConflict.REPORT_MISSING)
        evaluation = self._evaluation
        if evaluation is None:
            raise AiUnavailable("no AI provider")

        async def write(current: StoredAssessment) -> None:
            if current.report is None or current.challenge is None:
                return
            written = await evaluation.write_feedback(
                str(current.id),
                evaluation_evidence(current),
                _shown_scores(current.report),
                answer_key(current.challenge),
            )
            await self._assessments.record_feedback(current.id, written, self._clock())

        stored = (await self._step(assessment, _needs_feedback, write)).feedback
        if stored is None:
            raise step_conflict(StepConflict.FINISHED)
        return stored

    async def _advance(self, assessment: StoredAssessment) -> tuple[StoredAssessment, StoredTurn | None]:
        assessment = await self._step(assessment, _needs_question, self._ask_next)
        if assessment.status is AssessmentStatus.PENDING:
            assessment = await self._step(assessment, _needs_grade, self._try_grade)
        if assessment.status is AssessmentStatus.INTERVIEWING:
            return assessment, assessment.open_turn
        return assessment, None

    async def _ask_next(self, assessment: StoredAssessment) -> None:
        submission, challenge = assessment.submission, assessment.challenge
        if submission is None or challenge is None:
            return
        if len(assessment.turns) >= assessment.questions_due:
            await self._assessments.end_interview(assessment.id, self._clock())
            return
        turn = await self._ai_turn(assessment) or self._prepared_turn(assessment)
        if turn is None:  # no prepared question left: the interview ends with what was asked
            await self._assessments.end_interview(assessment.id, self._clock())
            return
        await self._assessments.add_turn(assessment.id, turn, self._clock())

    async def _ai_turn(self, assessment: StoredAssessment) -> StoredTurn | None:
        submission, challenge = assessment.submission, assessment.challenge
        if self._evaluation is None or submission is None or challenge is None:
            return None
        try:
            asked = await self._evaluation.next_question(
                str(assessment.id), evaluation_evidence(assessment), answer_key(challenge)
            )
        except AiUnavailable:
            return None  # both providers down, or out of time: a prepared question instead (BR-006)
        parts = answered_codes(submission.codes, submission.answered_parts)
        located = locate(asked.citation, parts)
        return StoredTurn(
            position=len(assessment.turns) + 1,
            question=asked.text,
            source=QuestionSource.AI,
            part=located.part if located else parts[0].part,
            citation=asked.citation,
            answer=None,
        )

    def _prepared_turn(self, assessment: StoredAssessment) -> StoredTurn | None:
        submission, challenge = assessment.submission, assessment.challenge
        if submission is None or challenge is None:
            return None
        prepared = next_prepared(challenge, submission.answered_parts, assessment.turns)
        if prepared is None:
            return None
        return StoredTurn(
            position=len(assessment.turns) + 1,
            question=prepared.text,
            source=QuestionSource.PREPARED,
            part=prepared.part,
            citation=None,
            answer=None,
        )

    async def _try_grade(self, assessment: StoredAssessment) -> None:
        """The grade when an AI answers; otherwise the assessment stays pending (BR-018)."""
        try:
            await self._grade(assessment)
        except AiUnavailable:
            return

    async def _grade(self, assessment: StoredAssessment) -> None:
        submission = assessment.submission
        if self._evaluation is None:
            raise AiUnavailable("no AI provider")
        if submission is None:
            return
        scores = await self._evaluation.grade(str(assessment.id), evaluation_evidence(assessment))
        report = grade(
            assessment.track,
            [part.result for part in submission.parts],
            reasoning=scores.reasoning,
            independence=scores.independence,
        )
        await self._assessments.record_grade(assessment.id, report, self._clock())

    async def _step(
        self,
        assessment: StoredAssessment,
        missing: Callable[[StoredAssessment], bool],
        work: Callable[[StoredAssessment], Awaitable[None]],
    ) -> StoredAssessment:
        """Do `work` once under the assessment's step lease while `missing` holds; answer what is stored.

        Read again after taking the lease: a holder that finished just before stored it already. A request
        that finds the lease taken reads too, and is refused with `step_running` only when the work is still
        missing.
        """
        if not missing(assessment):
            return assessment
        account_id = assessment.account_id
        lease = uuid4()
        now = self._clock()
        if not await self._assessments.acquire_step(assessment.id, lease, now, now + STEP_LEASE):
            current = await self._owned(assessment.id, account_id)
            if not missing(current):
                return current
            raise step_conflict(StepConflict.STEP_RUNNING)
        try:
            current = await self._owned(assessment.id, account_id)
            if missing(current):
                await work(current)
        finally:
            await self._assessments.release_step(assessment.id, lease)
        return await self._owned(assessment.id, account_id)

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


# How long one request holds the step lease: past the slowest step (an answered Python or TypeScript part's
# tests, and their check against the answer key, in parallel), so a live holder never loses it; a holder that
# died blocks the step for at most this long.
STEP_LEASE = timedelta(seconds=90)

_INTERVIEW_STEPS = frozenset({AssessmentStatus.SUBMITTED, AssessmentStatus.INTERVIEWING})


def _needs_submission(assessment: StoredAssessment) -> bool:
    return assessment.submission is None and assessment.status is AssessmentStatus.IN_PROGRESS


def _needs_question(assessment: StoredAssessment) -> bool:
    return assessment.status in _INTERVIEW_STEPS and assessment.open_turn is None


def _needs_grade(assessment: StoredAssessment) -> bool:
    return assessment.status is AssessmentStatus.PENDING


def _needs_feedback(assessment: StoredAssessment) -> bool:
    return assessment.report is not None and assessment.feedback is None


def _shown_scores(report: Report) -> ReportScores:
    return ReportScores(
        technical_score=report.technical,
        reasoning_score=report.reasoning,
        independence_score=report.independence,
    )


class Availability(StrEnum):
    OPEN = "open"
    UNAVAILABLE = "unavailable"  # the track is not offered (BR-001)
    IN_PROGRESS = "in_progress"  # another assessment is in progress (BR-014)
    WAITING = "waiting"  # the same track before the wait ends (BR-014)


@dataclass(frozen=True, slots=True, kw_only=True)
class TrackAvailability:
    track: Track
    availability: Availability
    opens_at: datetime | None = None
    assessment_id: UUID | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountAssessments:
    current: AssessmentSummary | None
    history: tuple[AssessmentSummary, ...]
    tracks: tuple[TrackAvailability, ...]


def _availability(track: Track, refused: AppError) -> TrackAvailability:
    match refused.code:
        case ErrorCode.ASSESSMENT_IN_PROGRESS:
            return TrackAvailability(
                track=track,
                availability=Availability.IN_PROGRESS,
                assessment_id=UUID(refused.details["assessment_id"]),
            )
        case ErrorCode.ASSESSMENT_WAITING_PERIOD:
            return TrackAvailability(
                track=track,
                availability=Availability.WAITING,
                opens_at=datetime.fromisoformat(refused.details["opens_at"]),
            )
        case _:
            return TrackAvailability(track=track, availability=Availability.UNAVAILABLE)
