"""Who may start an assessment on which track (BR-001, BR-014, D-11)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from src.domain.exceptions.assessment import AssessmentInProgress, TrackUnavailable, WaitingPeriod
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track

AVAILABLE_TRACKS = frozenset({Track.DATA_ENGINEER})


@dataclass(frozen=True, slots=True)
class PastAssessment:
    id: UUID
    track: Track
    status: AssessmentStatus
    ended_at: datetime | None


def check_start(track: Track, history: Iterable[PastAssessment], *, now: datetime, wait: timedelta) -> None:
    if track not in AVAILABLE_TRACKS:
        raise TrackUnavailable(track)
    last_end: datetime | None = None
    for past in history:
        if not past.status.is_finished:
            raise AssessmentInProgress(past.id)
        if past.track != track or past.ended_at is None:
            continue
        if last_end is None or past.ended_at > last_end:
            last_end = past.ended_at
    if last_end is not None and now < last_end + wait:
        raise WaitingPeriod(last_end + wait)
