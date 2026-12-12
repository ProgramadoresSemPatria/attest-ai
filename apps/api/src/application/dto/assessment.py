"""One assessment as the server stored it (BR-002, BR-004, BR-006, BR-007, BR-014, BR-015).

Read only by the use cases. The challenge's answer key travels inside it and must never reach a response, a
log or the model's prompt (BR-002): the presentation layer lists the fields it shows.
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.application.dto.challenge import ExecutionFailure, GeneratedChallenge, QueryOutcome
from src.application.dto.evaluation import TelemetryEvidence, TestOutcome
from src.application.services.feedback import CandidateFeedback
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.code_citation import CodeCitation
from src.domain.value_objects.report_scores import ReportScores
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class Submission:
    """The solution and what the server's own execution of it gave (BR-004)."""

    code: str = field(repr=False)
    # Malformed telemetry was discarded at the door (BR-005).
    telemetry: TelemetryEvidence | None = field(repr=False)
    tests: TestOutcome
    # The executions the assessment spent (BR-007, BR-010). Only the submission runs code until D-05.
    executions: int
    # The candidate's own result on the visible dataset, cut to what is shown; None when the run stopped.
    visible: QueryOutcome | None = field(repr=False)
    stopped: ExecutionFailure | None
    submitted_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredTurn:
    """One interview question with the code lines it cites, and the answer once given (BR-006)."""

    position: int  # 1, 2 or 3
    question: str
    citation: CodeCitation
    answer: str | None = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class AssessmentRecord:
    id: UUID
    account_id: UUID
    track: Track
    status: AssessmentStatus
    created_at: datetime
    ended_at: datetime | None
    challenge: GeneratedChallenge = field(repr=False)
    submission: Submission | None
    turns: tuple[StoredTurn, ...]
    interview_ended_at: datetime | None
    report: ReportScores | None = field(repr=False)
    feedback: CandidateFeedback | None = field(repr=False)

    @property
    def open_turn(self) -> StoredTurn | None:
        """The question waiting for its answer, if any."""
        return next((turn for turn in self.turns if turn.answer is None), None)


@dataclass(frozen=True, slots=True, kw_only=True)
class NewAssessment:
    id: UUID
    account_id: UUID
    track: Track
    challenge: GeneratedChallenge = field(repr=False)
    created_at: datetime
