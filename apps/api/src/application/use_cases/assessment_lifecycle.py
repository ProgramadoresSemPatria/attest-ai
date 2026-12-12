"""An assessment from start to feedback (BR-001 to BR-007, BR-014, BR-015): the server decides every step.

Each step reads the stored assessment and does only what is missing, so every request is idempotent and every
provider failure is resumable (BR-006):

- `start`: BR-014 check, a new challenge from the AI, each part's answer key run once in the executor (a part
  whose expected solution does not run, or whose starter code already passes, discards the challenge), stored.
- `submit`: the solution, one query per part, runs once in the isolated executor (BR-003, BR-004) and is
  stored with the server's test outcome; then the first question. The same solution sent again returns what
  is stored.
- `respond`: the answer to the open question is stored once; then the next question, or the interview ends
  (after the 3rd answer, or the 2nd when the AI has nothing more to ask).
- `question`: resumes the interview after a provider failure: the open question, asking it if missing.
- `report` and `feedback`: separate steps, each stored once (BR-007, BR-015). A failed feedback keeps the
  stored report, which is never graded again.
- `abandon`: ends an assessment in progress as abandoned, also one left pending by an AI failure (BR-014).

Running the solution and every AI step take the assessment's step lease first: of two concurrent requests,
one does the work and the other is refused with `step_running` (retryable), so a solution never runs twice
and nothing is graded twice. A retry after the holder finished reads what it stored.

When no provider answers, `AiUnavailable` propagates and what was stored stays: the assessment is pending and
the same request resumes it. Every AI call carries the assessment id, so the ADR 0001 per-assessment cap
counts all of them. The caller opens the route's AI operation; the execution's time limit also fits inside
it, so a step that runs code and asks a question answers within the route deadline.

Nothing here decides a pass: the status stays in progress after the report until D-03 sets the minimum score.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from src.application.dto.assessment import (
    AssessmentRecord,
    NewAssessment,
    PartSubmission,
    StoredTurn,
    Submission,
)
from src.application.dto.challenge import ChallengePart, QueryOutcome, QueryRows, SqlPartContent, SqlRun
from src.application.dto.evaluation import (
    AnswerKey,
    EvaluationEvidence,
    InterviewTurn,
    TelemetryEvidence,
)
from src.application.ports.ai import AiUnavailable
from src.application.ports.assessment_store import AssessmentStore
from src.application.ports.auth import AttemptCounter
from src.application.ports.challenge import ChallengeGenerator, SqlExecutor
from src.application.services.ai_operation import current_ai_operation
from src.application.services.evaluation_content import INTERVIEW_MAX_TURNS
from src.application.services.feedback import CandidateFeedback
from src.application.services.sql_tests import answer_key_runs, part_datasets, passed_tests
from src.application.services.submission_document import (
    answer_key_texts,
    challenge_text,
    submitted_document,
)
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation
from src.domain.exceptions.assessment import (
    AssessmentNotFound,
    AssessmentStepConflict,
    InterviewOver,
    StepConflict,
)
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_limits import EXECUTION_COUNT_WINDOW, EXECUTIONS_PER_ASSESSMENT
from src.domain.policies.assessment_start import require_can_start
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track
from src.utils.time import utc_now

logger = logging.getLogger(__name__)

# ADR 0002: one execution's wall-clock limit (PoC value), cut further to what the route's AI operation has
# left, so the answer still reaches the BFF in time.
EXECUTION_TIME_LIMIT_SECONDS = 3.0
# The candidate's own rows shown back from each part's visible tables.
VISIBLE_ROWS = 50
# How long one request holds the step lease: past the route deadline (8 s), so a live holder never loses it;
# a holder that died blocks the step for at most this long.
STEP_LEASE = timedelta(seconds=30)


class AssessmentLifecycle:
    def __init__(
        self,
        *,
        store: AssessmentStore,
        generator: ChallengeGenerator,
        executor: SqlExecutor,
        evaluation: AssessmentEvaluation,
        executions: AttemptCounter,
        retry_wait: timedelta,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._generator = generator
        self._executor = executor
        self._evaluation = evaluation
        self._executions = executions
        self._retry_wait = retry_wait
        self._clock = clock

    async def check_can_start(self, account_id: UUID, track: Track) -> None:
        """BR-001, BR-003, BR-014, before anything is spent; `start` checks again, and the database last."""
        require_can_start(
            track=track,
            in_progress=await self._store.in_progress(account_id),
            last_not_passed_end=await self._store.last_not_passed_end(account_id, track),
            wait=self._retry_wait,
            now=self._clock(),
        )

    async def start(self, account_id: UUID, track: Track) -> AssessmentRecord:
        await self.check_can_start(account_id, track)
        assessment_id = uuid4()
        challenge = await self._generator.generate_challenge(track, str(assessment_id))
        for position, part in enumerate(challenge.parts):
            if not await self._answer_key_holds(part, parts_left=len(challenge.parts) - position):
                # A part whose expected solution does not run would fail every candidate, and one whose
                # starter code already passes tests nothing.
                logger.warning("generated challenge discarded: part %d failed its answer key check", position)
                raise AiUnavailable("generated challenge discarded")
        await self._store.create(
            NewAssessment(
                id=assessment_id,
                account_id=account_id,
                track=track,
                challenge=challenge,
                created_at=self._clock(),
            )
        )
        return await self._owned(assessment_id, account_id)

    async def _answer_key_holds(self, part: ChallengePart, *, parts_left: int) -> bool:
        if not isinstance(part.content, SqlPartContent):
            return False  # only SQL runs until the D-01 sandbox exists; the track policy refuses the rest
        datasets = part_datasets(part.content)
        check = await self._executor.run(
            datasets=datasets,
            expected=part.expected_solution,
            candidate=part.starter_code,
            time_limit_seconds=_execution_time_limit(parts_left),
        )
        if not answer_key_runs(check, len(datasets)):
            return False
        return passed_tests(check, len(datasets)).passed < len(datasets)

    async def view(self, account_id: UUID, assessment_id: UUID) -> AssessmentRecord:
        return await self._owned(assessment_id, account_id)

    async def submit(
        self,
        account_id: UUID,
        assessment_id: UUID,
        codes: tuple[str, ...],
        telemetry: TelemetryEvidence | None,
    ) -> tuple[AssessmentRecord, StoredTurn | None]:
        """`codes` holds one query per part, in the challenge's order."""
        record = await self._owned(assessment_id, account_id)
        _require_in_progress(record)
        if len(codes) != len(record.challenge.parts):
            raise AppError(ErrorCode.VALIDATION_ERROR)

        async def execute(current: AssessmentRecord) -> None:
            await self._execute_submission(current, codes, telemetry)

        record = await self._step(record, lambda current: current.submission is None, execute)
        if record.submission is None or record.submission.codes != codes:
            _require_in_progress(record)
            raise AssessmentStepConflict(StepConflict.ALREADY_SUBMITTED)
        return await self._ensure_question(record)

    async def question(
        self, account_id: UUID, assessment_id: UUID
    ) -> tuple[AssessmentRecord, StoredTurn | None]:
        record = await self._owned(assessment_id, account_id)
        _require_in_progress(record)
        if record.submission is None:
            raise AssessmentStepConflict(StepConflict.NOT_SUBMITTED)
        return await self._ensure_question(record)

    async def respond(
        self, account_id: UUID, assessment_id: UUID, position: int, answer: str
    ) -> tuple[AssessmentRecord, StoredTurn | None]:
        record = await self._owned(assessment_id, account_id)
        _require_in_progress(record)
        if record.submission is None:
            raise AssessmentStepConflict(StepConflict.NOT_SUBMITTED)
        stored = next((turn for turn in record.turns if turn.position == position), None)
        if stored is not None and stored.answer is not None:
            if stored.answer != answer:  # a retry of the same answer resumes; another answer is refused
                raise AssessmentStepConflict(StepConflict.NOT_THE_OPEN_TURN)
        elif record.interview_ended_at is not None or position > INTERVIEW_MAX_TURNS:
            raise InterviewOver
        elif stored is None:
            raise AssessmentStepConflict(StepConflict.NOT_THE_OPEN_TURN)
        else:
            await self._store.record_answer(assessment_id, position, answer, self._clock())
            record = await self._owned(assessment_id, account_id)
            if next(turn for turn in record.turns if turn.position == position).answer != answer:
                raise AssessmentStepConflict(StepConflict.NOT_THE_OPEN_TURN)  # a concurrent answer won
        return await self._ensure_question(record)

    async def report(self, account_id: UUID, assessment_id: UUID) -> ReportScores:
        record = await self._owned(assessment_id, account_id)
        if record.report is not None:
            return record.report
        _require_in_progress(record)
        if record.interview_ended_at is None:
            raise AssessmentStepConflict(StepConflict.INTERVIEW_NOT_FINISHED)

        async def grade(current: AssessmentRecord) -> None:
            scores = await self._evaluation.grade(str(assessment_id), _evidence(current))
            await self._store.record_report(assessment_id, scores, self._clock())

        stored = (await self._step(record, lambda current: current.report is None, grade)).report
        if stored is None:  # finished (abandoned) between the read and the write: nothing was stored
            raise AssessmentStepConflict(StepConflict.FINISHED)
        return stored

    async def feedback(self, account_id: UUID, assessment_id: UUID) -> CandidateFeedback:
        record = await self._owned(assessment_id, account_id)
        if record.feedback is not None:
            return record.feedback
        _require_in_progress(record)
        if record.report is None:
            raise AssessmentStepConflict(StepConflict.REPORT_MISSING)

        async def write(current: AssessmentRecord) -> None:
            if current.report is None:
                raise AssessmentStepConflict(StepConflict.REPORT_MISSING)
            written = await self._evaluation.write_feedback(
                str(assessment_id), _evidence(current), current.report, _answer_key(current)
            )
            await self._store.record_feedback(assessment_id, written, self._clock())

        stored = (await self._step(record, lambda current: current.feedback is None, write)).feedback
        if stored is None:
            raise AssessmentStepConflict(StepConflict.FINISHED)
        return stored

    async def abandon(self, account_id: UUID, assessment_id: UUID) -> AssessmentRecord:
        record = await self._owned(assessment_id, account_id)
        if record.status is AssessmentStatus.IN_PROGRESS:
            await self._store.abandon(assessment_id, self._clock())
            record = await self._owned(assessment_id, account_id)
        if record.status is not AssessmentStatus.ABANDONED:
            raise AssessmentStepConflict(StepConflict.FINISHED)
        return record

    async def _owned(self, assessment_id: UUID, account_id: UUID) -> AssessmentRecord:
        record = await self._store.get_owned(assessment_id, account_id)
        if record is None:
            raise AssessmentNotFound
        return record

    async def _step(
        self,
        record: AssessmentRecord,
        missing: Callable[[AssessmentRecord], bool],
        work: Callable[[AssessmentRecord], Awaitable[None]],
    ) -> AssessmentRecord:
        """Do `work` once under the assessment's step lease while `missing` holds; answer what is stored.

        Read again after taking the lease: a holder that finished just before stored it already. A request
        that finds the lease taken reads too, and is refused with `step_running` only when the work is still
        missing.
        """
        if not missing(record):
            return record
        lease = uuid4()
        now = self._clock()
        if not await self._store.acquire_step(record.id, lease, now, now + STEP_LEASE):
            current = await self._owned(record.id, record.account_id)
            if not missing(current):
                return current
            _require_in_progress(current)
            raise AssessmentStepConflict(StepConflict.STEP_RUNNING)
        try:
            current = await self._owned(record.id, record.account_id)
            if missing(current):
                await work(current)
        finally:
            await self._store.release_step(record.id, lease)
        return await self._owned(record.id, record.account_id)

    async def _execute_submission(
        self, record: AssessmentRecord, codes: tuple[str, ...], telemetry: TelemetryEvidence | None
    ) -> None:
        key = f"assessment_executions:{record.id}"
        if await self._executions.count(key) >= EXECUTIONS_PER_ASSESSMENT:
            raise AppError(ErrorCode.TOO_MANY_ATTEMPTS)
        parts: list[PartSubmission] = []
        sql_parts = record.challenge.parts
        for position, (part, code) in enumerate(zip(sql_parts, codes, strict=True)):
            if not isinstance(part.content, SqlPartContent):
                raise AssessmentStepConflict(StepConflict.FINISHED)  # unreachable: only SQL tracks start
            datasets = part_datasets(part.content)
            run = await self._executor.run(
                datasets=datasets,
                expected=part.expected_solution,
                candidate=code,
                time_limit_seconds=_execution_time_limit(len(sql_parts) - position),
            )
            parts.append(
                PartSubmission(
                    code=code,
                    tests=passed_tests(run, len(datasets)),
                    visible=_visible(run),
                    stopped=run.stopped,
                )
            )
        # One execution per submission, counted once every part ran, stopped or not (ADR 0002); a busy
        # executor raised before anything was counted.
        spent = await self._executions.increment(key, EXECUTION_COUNT_WINDOW)
        submission = Submission(
            parts=tuple(parts),
            telemetry=telemetry,
            executions=spent,
            submitted_at=self._clock(),
        )
        # False when a concurrent submission won: the caller reads and compares what is stored.
        await self._store.record_submission(record.id, submission)

    async def _ensure_question(self, record: AssessmentRecord) -> tuple[AssessmentRecord, StoredTurn | None]:
        """The open question, asking the next one when none is open, or None once the interview has ended."""
        record = await self._step(record, _needs_question, self._ask_next)
        if record.interview_ended_at is not None:
            return record, None
        return record, record.open_turn

    async def _ask_next(self, record: AssessmentRecord) -> None:
        if len(record.turns) >= INTERVIEW_MAX_TURNS:
            await self._store.end_interview(record.id, self._clock())
            return
        asked = await self._evaluation.next_question(str(record.id), _evidence(record), _answer_key(record))
        if asked is None:
            await self._store.end_interview(record.id, self._clock())
            return
        turn = StoredTurn(
            position=len(record.turns) + 1, question=asked.text, citation=asked.citation, answer=None
        )
        await self._store.add_turn(record.id, turn, self._clock())


def _needs_question(record: AssessmentRecord) -> bool:
    return (
        record.status is AssessmentStatus.IN_PROGRESS
        and record.interview_ended_at is None
        and record.open_turn is None
    )


def _require_in_progress(record: AssessmentRecord) -> None:
    if record.status is not AssessmentStatus.IN_PROGRESS:
        raise AssessmentStepConflict(StepConflict.FINISHED)


def _execution_time_limit(runs_left: int) -> float:
    """One run's share of what the route's AI operation has left, at most the ADR 0002 limit."""
    operation = current_ai_operation()
    if operation is None:
        return EXECUTION_TIME_LIMIT_SECONDS
    return min(EXECUTION_TIME_LIMIT_SECONDS, operation.remaining_seconds() / max(1, runs_left))


def _visible(run: SqlRun) -> QueryOutcome | None:
    if run.stopped is not None or not run.cases:
        return None
    candidate = run.cases[0].candidate
    if isinstance(candidate, QueryRows) and len(candidate.rows) > VISIBLE_ROWS:
        return replace(candidate, rows=candidate.rows[:VISIBLE_ROWS], truncated=True)
    return candidate


def _evidence(record: AssessmentRecord) -> EvaluationEvidence:
    """What the AI steps read, built only from what the server stored (BR-004); no answer key in it."""
    submission = record.submission
    if submission is None:
        raise AssessmentStepConflict(StepConflict.NOT_SUBMITTED)
    return EvaluationEvidence(
        track=record.track,
        challenge_statement=challenge_text(record.challenge),
        submitted_code=submitted_document(submission.codes),
        tests=submission.tests,
        executions=submission.executions,
        hints_used=None,  # D-05: no route serves hints yet
        telemetry=submission.telemetry,
        turns=tuple(
            InterviewTurn(question=turn.question, answer=turn.answer, citation=turn.citation)
            for turn in record.turns
            if turn.answer is not None
        ),
    )


def _answer_key(record: AssessmentRecord) -> AnswerKey:
    expected, hidden = answer_key_texts(record.challenge)
    return AnswerKey(expected_solution=expected, hidden_tests=hidden)
