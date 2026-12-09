from datetime import UTC, datetime, timedelta

from src.domain.policies.challenge_deadline import accepts_draft, accepts_submission, deadline_for, time_left

SHOWN = datetime(2026, 12, 9, 12, tzinfo=UTC)
GRACE = timedelta(seconds=30)
DEADLINE = deadline_for(SHOWN, minutes=60)


def test_br016_the_clock_starts_when_the_challenge_is_shown() -> None:
    assert DEADLINE == SHOWN + timedelta(minutes=60)


def test_br016_a_reload_sees_the_time_left_from_the_server() -> None:
    assert time_left(DEADLINE, now=SHOWN + timedelta(minutes=40)) == timedelta(minutes=20)
    assert time_left(DEADLINE, now=SHOWN + timedelta(minutes=61)) == timedelta(0)


def test_br016_submission_accepted_up_to_30_seconds_after_the_end() -> None:
    assert accepts_submission(DEADLINE, now=DEADLINE - timedelta(minutes=1), grace=GRACE)
    assert accepts_submission(DEADLINE, now=DEADLINE + GRACE, grace=GRACE)
    assert not accepts_submission(DEADLINE, now=DEADLINE + GRACE + timedelta(seconds=1), grace=GRACE)


def test_br016_drafts_are_saved_only_while_the_time_runs() -> None:
    assert accepts_draft(DEADLINE, now=DEADLINE - timedelta(seconds=1))
    assert not accepts_draft(DEADLINE, now=DEADLINE)
