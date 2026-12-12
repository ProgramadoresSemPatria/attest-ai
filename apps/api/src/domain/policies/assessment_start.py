"""Who may start an assessment on which track (BR-001, BR-014)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track

# Tracks whose candidate code can run today. The generator also writes Full Stack and AI Engineer challenges,
# but their code waits for the D-01 sandbox: starting one would lock the account in an assessment nobody can
# finish.
AVAILABLE_TRACKS = frozenset({Track.DATA_ENGINEER})


@dataclass(frozen=True, slots=True)
class PastAssessment:
    """One of the account's assessments, finished or not: only what the rule needs."""

    id: UUID
    track: Track
    status: AssessmentStatus
    ended_at: datetime | None


def check_start(track: Track, history: Iterable[PastAssessment], *, now: datetime, wait: timedelta) -> None:
    """Refuse an unavailable track, a second assessment in progress, or the same track before the wait."""
    if track not in AVAILABLE_TRACKS:
        raise AppError(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)
    opens_at = now
    for past in history:
        if not past.status.is_finished:
            raise AppError(ErrorCode.ASSESSMENT_IN_PROGRESS, {"assessment_id": str(past.id)})
        if past.track is track and past.ended_at is not None:
            opens_at = max(opens_at, past.ended_at + wait)
    if opens_at > now:
        raise AppError(ErrorCode.ASSESSMENT_WAITING_PERIOD, {"opens_at": opens_at.isoformat()})
