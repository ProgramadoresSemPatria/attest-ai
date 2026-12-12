"""Whether an account may start an assessment on a track (BR-001, BR-003, BR-014).

Pure: it reads stored facts.

The database enforces "one in progress per account" on its own (a unique index); this check runs first so a
refused start spends no AI call, and names the assessment in progress.
"""

from datetime import datetime, timedelta
from uuid import UUID

from src.domain.exceptions.assessment import AssessmentInProgress, TrackUnavailable, TrackWaitingPeriod
from src.domain.value_objects.track import Track

# BR-003: Python and JavaScript run only in the D-01 sandbox; until it exists those tracks stay off.
AVAILABLE_TRACKS = frozenset({Track.DATA_ENGINEER})


def require_can_start(
    *,
    track: Track,
    in_progress: UUID | None,
    last_not_passed_end: datetime | None,
    wait: timedelta,
    now: datetime,
) -> None:
    """Refuse when the track is off, an assessment is in progress, or the track's waiting period runs.

    `last_not_passed_end` is when the account's latest assessment on this track that did not pass (abandoned
    included) ended; `wait` is the configured N days of BR-014 (D-11).
    """
    if track not in AVAILABLE_TRACKS:
        raise TrackUnavailable
    if in_progress is not None:
        raise AssessmentInProgress(in_progress)
    if last_not_passed_end is not None and now < last_not_passed_end + wait:
        raise TrackWaitingPeriod(last_not_passed_end + wait)
