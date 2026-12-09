from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.domain.exceptions.assessment import AssessmentInProgress, TrackUnavailable, WaitingPeriod
from src.domain.policies.assessment_start import PastAssessment, check_start
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)
WAIT = timedelta(days=30)


def ended(track: Track, status: AssessmentStatus, days_ago: float) -> PastAssessment:
    return PastAssessment(id=uuid4(), track=track, status=status, ended_at=NOW - timedelta(days=days_ago))


def test_br001_track_outside_the_three_is_refused() -> None:
    with pytest.raises(ValueError):
        Track("python_engineer")


def test_br001_first_assessment_on_an_available_track_is_allowed() -> None:
    check_start(Track.DATA_ENGINEER, [], now=NOW, wait=WAIT)


@pytest.mark.parametrize("track", [Track.AI_ENGINEER, Track.FULL_STACK_ENGINEER])
def test_br001_tracks_without_a_sandbox_are_refused(track: Track) -> None:
    with pytest.raises(TrackUnavailable):
        check_start(track, [], now=NOW, wait=WAIT)


@pytest.mark.parametrize(
    "status",
    [
        AssessmentStatus.GENERATING,
        AssessmentStatus.IN_PROGRESS,
        AssessmentStatus.SUBMITTED,
        AssessmentStatus.INTERVIEWING,
        AssessmentStatus.PENDING,
    ],
)
def test_br014_assessment_in_progress_blocks_any_start_and_is_named(status: AssessmentStatus) -> None:
    current = PastAssessment(id=uuid4(), track=Track.DATA_ENGINEER, status=status, ended_at=None)
    with pytest.raises(AssessmentInProgress) as refused:
        check_start(Track.DATA_ENGINEER, [current], now=NOW, wait=WAIT)
    assert refused.value.assessment_id == current.id


@pytest.mark.parametrize(
    "status", [AssessmentStatus.NOT_PASSED, AssessmentStatus.ABANDONED, AssessmentStatus.PASSED]
)
def test_br014_same_track_waits_30_days_whatever_the_outcome(status: AssessmentStatus) -> None:
    last = ended(Track.DATA_ENGINEER, status, days_ago=29)
    with pytest.raises(WaitingPeriod) as refused:
        check_start(Track.DATA_ENGINEER, [last], now=NOW, wait=WAIT)
    assert refused.value.opens_at == NOW + timedelta(days=1)

    check_start(Track.DATA_ENGINEER, [ended(Track.DATA_ENGINEER, status, days_ago=30)], now=NOW, wait=WAIT)


def test_br014_the_latest_finished_assessment_on_the_track_sets_the_wait() -> None:
    history = [
        ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, days_ago=90),
        ended(Track.DATA_ENGINEER, AssessmentStatus.PASSED, days_ago=10),
    ]
    with pytest.raises(WaitingPeriod) as refused:
        check_start(Track.DATA_ENGINEER, history, now=NOW, wait=WAIT)
    assert refused.value.opens_at == NOW + timedelta(days=20)


def test_br014_another_track_opens_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    both = frozenset({Track.DATA_ENGINEER, Track.AI_ENGINEER})
    monkeypatch.setattr("src.domain.policies.assessment_start.AVAILABLE_TRACKS", both)
    last = ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, days_ago=0)
    check_start(Track.AI_ENGINEER, [last], now=NOW, wait=WAIT)


def test_br014_a_zero_wait_opens_the_same_track_at_once() -> None:
    last = ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, days_ago=0)
    check_start(Track.DATA_ENGINEER, [last], now=NOW, wait=timedelta(0))


def test_br014_finished_statuses() -> None:
    finished = {s for s in AssessmentStatus if s.is_finished}
    assert finished == {AssessmentStatus.PASSED, AssessmentStatus.NOT_PASSED, AssessmentStatus.ABANDONED}
