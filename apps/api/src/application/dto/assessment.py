"""One assessment as the server stored it (BR-002, BR-004, BR-006, BR-007, BR-014, BR-015, BR-017, BR-018).

Read only by the use cases. The challenge's answer key travels inside it and must never reach a response, a
log or the model's prompt (BR-002): the presentation layer lists the fields it shows.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.application.dto.challenge import GeneratedChallenge
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.services.feedback import CandidateFeedback
from src.domain.entities.report import PartResult, Report
from src.domain.policies.interview_length import questions_for
from src.domain.policies.score import not_passed_reasons
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.not_passed_reason import NotPassedReason
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class PartSubmission:
    """One part's code and what the server's own run of its tests gave (BR-004).

    An unanswered part (blank, or the starter code) is not run: 0 hidden tests passed (BR-006, BR-007).
    `visible_error` is the error on the visible data or tests, safe to show; a hidden one never comes here.
    """

    code: str = field(repr=False)
    answered: bool
    visible_pass: bool
    visible_error: str | None = field(repr=False)
    hidden_passed: int
    hidden_total: int

    @property
    def result(self) -> PartResult:
        return PartResult(hidden_passed=self.hidden_passed, hidden_total=self.hidden_total)


@dataclass(frozen=True, slots=True, kw_only=True)
class Submission:
    """The whole challenge's solution, one entry per part in the challenge's order (BR-004)."""

    parts: tuple[PartSubmission, ...]
    # Malformed telemetry was discarded at the door (BR-005).
    telemetry: TelemetryEvidence | None = field(repr=False)
    # The executions spent before submitting (BR-019): the BR-010 counter, read and never raised here.
    executions: int
    submitted_at: datetime

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(part.code for part in self.parts)

    @property
    def answered_parts(self) -> tuple[int, ...]:
        """The 1-based numbers of the answered parts, in order."""
        return tuple(number for number, part in enumerate(self.parts, start=1) if part.answered)

    @property
    def tests(self) -> TestOutcome:
        """Every part's hidden tests together: a count, not a score."""
        return TestOutcome(
            passed=sum(part.hidden_passed for part in self.parts),
            total=sum(part.hidden_total for part in self.parts),
        )


class QuestionSource(StrEnum):
    """Where an interview question came from (BR-006): the AI, or the challenge's prepared questions when
    no AI answered."""

    AI = "ai"
    PREPARED = "prepared"


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredTurn:
    """One interview question about one answered part, and the answer once given (BR-006).

    An AI question cites lines of the submitted code; a prepared one is about the challenge and cites none.
    """

    position: int  # 1 to 3
    question: str
    source: QuestionSource
    part: int  # 1-based
    citation: CodeCitation | None
    answer: str | None = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredAssessment:
    """An account's assessment as stored. `challenge` holds the answer key: out of the repr (BR-002).

    `challenge` and `deadline` are None until the challenge is generated. `report` is the BR-007 grade,
    stored once with the end of the assessment; None before it, and for an assessment that ended without a
    grade (time over, no part answered, abandoned).
    """

    id: UUID
    account_id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None
    ended_at: datetime | None
    challenge: GeneratedChallenge | None = field(repr=False)
    submission: Submission | None = field(default=None, repr=False)
    turns: tuple[StoredTurn, ...] = ()
    interview_ended_at: datetime | None = None
    report: Report | None = field(default=None, repr=False)
    feedback: CandidateFeedback | None = field(default=None, repr=False)

    @property
    def questions_due(self) -> int:
        """The interview's fixed number of questions (BR-006); 0 before submitting."""
        return 0 if self.submission is None else questions_for(len(self.submission.answered_parts))

    @property
    def open_turn(self) -> StoredTurn | None:
        """The question waiting for its answer, if any."""
        return next((turn for turn in self.turns if turn.answer is None), None)

    @property
    def not_passed_reasons(self) -> tuple[NotPassedReason, ...]:
        """Why it ended as not passed, from what is stored (BR-015); empty for any other status."""
        if self.status is not AssessmentStatus.NOT_PASSED:
            return ()
        if self.submission is None:
            return (NotPassedReason.TIME_OVER,)
        if self.report is None:
            return (NotPassedReason.NOTHING_ANSWERED,)
        return not_passed_reasons(self.track, [part.result for part in self.submission.parts], self.report)


@dataclass(frozen=True, slots=True, kw_only=True)
class AssessmentSummary:
    """One of the account's assessments as a list shows it: no challenge, no code, no score (BR-014)."""

    id: UUID
    track: Track
    status: AssessmentStatus
    started_at: datetime
    deadline: datetime | None
    ended_at: datetime | None
    has_report: bool
