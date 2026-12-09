"""Challenge time, counted by the server from when the challenge is shown (BR-016)."""

from datetime import datetime, timedelta


def deadline_for(shown_at: datetime, *, minutes: int) -> datetime:
    return shown_at + timedelta(minutes=minutes)


def time_left(deadline: datetime, *, now: datetime) -> timedelta:
    return max(deadline - now, timedelta(0))


def accepts_draft(deadline: datetime, *, now: datetime) -> bool:
    return now < deadline


def accepts_submission(deadline: datetime, *, now: datetime, grace: timedelta) -> bool:
    return now <= deadline + grace
