"""The challenge time, counted by the server from when the challenge is shown (BR-017)."""

from datetime import datetime, timedelta

# Covers a slow connection at the end of the time.
SUBMISSION_GRACE = timedelta(seconds=30)

# An assessment still generating after this lost its process (a crash, a deploy) and is discarded. Above the
# longest generation: 3 attempts of 15 s on each of 2 providers, plus the waits between them, under 100 s.
GENERATION_LIMIT = timedelta(minutes=5)


def deadline_for(shown_at: datetime, *, minutes: int) -> datetime:
    return shown_at + timedelta(minutes=minutes)


def overdue_before(*, now: datetime) -> datetime:
    """A challenge whose deadline is before this is over: the time and the grace have both passed."""
    return now - SUBMISSION_GRACE
