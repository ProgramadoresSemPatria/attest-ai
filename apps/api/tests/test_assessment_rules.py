"""Who may start an assessment, and when its challenge time ends (BR-001, BR-014, BR-017)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.assessment_start import AVAILABLE_TRACKS, CODE_TRACKS, PastAssessment, check_start
from src.domain.policies.challenge_time import deadline_for, overdue_before
from src.domain.value_objects.assessment_status import AssessmentStatus
from src.domain.value_objects.track import Track
from src.main import open_tracks
from tests.conftest import make_settings

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
WAIT = timedelta(days=30)
OTHER = timedelta(days=7)
FINISHED = [AssessmentStatus.PASSED, AssessmentStatus.NOT_PASSED, AssessmentStatus.ABANDONED]
OPEN = [status for status in AssessmentStatus if status not in FINISHED]


def ended(track: Track, status: AssessmentStatus, days_ago: float) -> PastAssessment:
    return PastAssessment(id=uuid4(), track=track, status=status, ended_at=NOW - timedelta(days=days_ago))


def test_br014_only_passed_not_passed_and_abandoned_are_finished() -> None:
    assert [status for status in AssessmentStatus if status.is_finished] == FINISHED


def test_br001_the_first_assessment_on_an_available_track_is_allowed() -> None:
    check_start(Track.DATA_ENGINEER, [], now=NOW, wait=WAIT, other_tracks_wait=OTHER)


@pytest.mark.parametrize("track", [Track.AI_ENGINEER, Track.FULL_STACK_ENGINEER])
def test_br001_a_track_whose_code_cannot_run_yet_is_refused(track: Track) -> None:
    with pytest.raises(AppError) as refused:
        check_start(track, [], now=NOW, wait=WAIT, other_tracks_wait=OTHER)
    assert refused.value.code is ErrorCode.CHALLENGE_TRACK_UNAVAILABLE


@pytest.mark.parametrize("track", [Track.AI_ENGINEER, Track.FULL_STACK_ENGINEER])
def test_br001_a_code_track_starts_once_opened(track: Track) -> None:
    check_start(
        track, [], now=NOW, wait=WAIT, other_tracks_wait=OTHER, open_tracks=AVAILABLE_TRACKS | CODE_TRACKS
    )


@pytest.mark.parametrize(
    ("asked", "token", "opened"), [(False, "t", False), (True, "", False), (True, "t", True)]
)
def test_br001_code_tracks_open_only_when_asked_and_with_a_sandbox(
    asked: bool, token: str, opened: bool
) -> None:
    tracks = open_tracks(make_settings(code_tracks_open=asked, railway_sandbox_token=token))
    assert tracks.issuperset(CODE_TRACKS) is opened
    assert tracks.issuperset(AVAILABLE_TRACKS)


@pytest.mark.parametrize("status", OPEN)
def test_br014_an_assessment_in_progress_blocks_any_start_and_is_named(status: AssessmentStatus) -> None:
    current = PastAssessment(id=uuid4(), track=Track.FULL_STACK_ENGINEER, status=status, ended_at=None)
    with pytest.raises(AppError) as refused:
        check_start(Track.DATA_ENGINEER, [current], now=NOW, wait=WAIT, other_tracks_wait=OTHER)
    assert refused.value.code is ErrorCode.ASSESSMENT_IN_PROGRESS
    assert refused.value.details == {"assessment_id": str(current.id)}


@pytest.mark.parametrize("status", FINISHED)
def test_br014_the_same_track_waits_whatever_the_outcome(status: AssessmentStatus) -> None:
    with pytest.raises(AppError) as refused:
        check_start(
            Track.DATA_ENGINEER,
            [ended(Track.DATA_ENGINEER, status, 29)],
            now=NOW,
            wait=WAIT,
            other_tracks_wait=OTHER,
        )
    assert refused.value.code is ErrorCode.ASSESSMENT_WAITING_PERIOD
    assert refused.value.details == {"opens_at": (NOW + timedelta(days=1)).isoformat()}

    check_start(
        Track.DATA_ENGINEER,
        [ended(Track.DATA_ENGINEER, status, 30)],
        now=NOW,
        wait=WAIT,
        other_tracks_wait=OTHER,
    )


def test_br014_the_latest_finished_assessment_on_the_track_sets_the_wait() -> None:
    history = [
        ended(Track.DATA_ENGINEER, AssessmentStatus.PASSED, 10),
        ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, 90),
    ]
    with pytest.raises(AppError) as refused:
        check_start(Track.DATA_ENGINEER, history, now=NOW, wait=WAIT, other_tracks_wait=OTHER)
    assert refused.value.details == {"opens_at": (NOW + timedelta(days=20)).isoformat()}


@pytest.mark.parametrize("status", [AssessmentStatus.NOT_PASSED, AssessmentStatus.ABANDONED])
def test_br014_another_track_waits_7_days_after_not_passing(status: AssessmentStatus) -> None:
    with pytest.raises(AppError) as refused:
        check_start(
            Track.DATA_ENGINEER,
            [ended(Track.FULL_STACK_ENGINEER, status, 6)],
            now=NOW,
            wait=WAIT,
            other_tracks_wait=OTHER,
        )
    assert refused.value.code is ErrorCode.ASSESSMENT_WAITING_PERIOD
    assert refused.value.details == {"opens_at": (NOW + timedelta(days=1)).isoformat()}

    week_old = ended(Track.FULL_STACK_ENGINEER, status, 7)
    check_start(Track.DATA_ENGINEER, [week_old], now=NOW, wait=WAIT, other_tracks_wait=OTHER)


def test_br014_another_track_opens_at_once_after_passing() -> None:
    last = ended(Track.FULL_STACK_ENGINEER, AssessmentStatus.PASSED, 0)
    check_start(Track.DATA_ENGINEER, [last], now=NOW, wait=WAIT, other_tracks_wait=OTHER)


def test_br014_the_wait_that_ends_last_applies() -> None:
    history = [
        ended(Track.FULL_STACK_ENGINEER, AssessmentStatus.NOT_PASSED, 1),
        ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, 28),
    ]
    with pytest.raises(AppError) as refused:
        check_start(Track.DATA_ENGINEER, history, now=NOW, wait=WAIT, other_tracks_wait=OTHER)
    assert refused.value.details == {"opens_at": (NOW + timedelta(days=6)).isoformat()}


def test_br014_both_waits_are_7_days_by_default() -> None:
    settings = make_settings()
    assert (settings.assessment_wait_days, settings.assessment_other_tracks_wait_days) == (7, 7)


def test_br014_a_zero_wait_opens_the_same_track_at_once() -> None:
    last = ended(Track.DATA_ENGINEER, AssessmentStatus.NOT_PASSED, 0)
    check_start(Track.DATA_ENGINEER, [last], now=NOW, wait=timedelta(0), other_tracks_wait=timedelta(0))


def test_br017_the_time_ends_60_minutes_after_the_challenge_is_shown() -> None:
    assert deadline_for(NOW, minutes=60) == NOW + timedelta(hours=1)


def test_br017_the_time_is_over_only_after_the_30_seconds_of_grace() -> None:
    deadline = deadline_for(NOW, minutes=60)
    assert deadline >= overdue_before(now=deadline + timedelta(seconds=30))
    assert deadline < overdue_before(now=deadline + timedelta(seconds=31))
