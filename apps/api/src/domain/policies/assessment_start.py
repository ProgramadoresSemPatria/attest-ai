"""Who may start an assessment on which track (BR-001, BR-014)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track

# Tracks whose candidate code runs without the sandbox (SQL, ADR 0002).
AVAILABLE_TRACKS = frozenset({Track.DATA_ENGINEER})
# Tracks whose code runs only in the sandbox (ADR 0011): opened by configuration, once the sandbox exists and
# a submission can run them, or the account would be locked in an assessment nobody can finish.
CODE_TRACKS = frozenset({Track.FULL_STACK_ENGINEER, Track.AI_ENGINEER})


@dataclass(frozen=True, slots=True)
class PastAssessment:
    """One of the account's assessments, finished or not: only what the rule needs."""

    id: UUID
    track: Track
    status: AssessmentStatus
    ended_at: datetime | None


def check_start(
    track: Track,
    history: Iterable[PastAssessment],
    *,
    now: datetime,
    wait: timedelta,
    other_tracks_wait: timedelta,
    open_tracks: frozenset[Track] = AVAILABLE_TRACKS,
) -> None:
    """Refuse a track not in `open_tracks`, a second assessment in progress, the same track before `wait`, or
    another track before `other_tracks_wait` when the last one did not pass (abandoned included)."""
    if track not in open_tracks:
        raise AppError(ErrorCode.CHALLENGE_TRACK_UNAVAILABLE)
    opens_at = now
    for past in history:
        if not past.status.is_finished:
            raise AppError(ErrorCode.ASSESSMENT_IN_PROGRESS, {"assessment_id": str(past.id)})
        if past.ended_at is None:
            continue
        if past.track is track:
            opens_at = max(opens_at, past.ended_at + wait)
        elif past.status is not AssessmentStatus.PASSED:
            opens_at = max(opens_at, past.ended_at + other_tracks_wait)
    if opens_at > now:
        raise AppError(ErrorCode.ASSESSMENT_WAITING_PERIOD, {"opens_at": opens_at.isoformat()})
