"""Read an HTTP `Retry-After` header (RFC 9110, section 10.2.3): whole seconds or an HTTP-date.

The AI transport waits this long before its next attempt instead of its own backoff, and gives up at once
when the wait would pass the operation's deadline. A value it cannot read counts as absent.
"""

from datetime import datetime
from email.utils import parsedate_to_datetime


def retry_after_seconds(value: str | None, *, now: datetime) -> float | None:
    """Seconds to wait from `now` (aware), 0 for a date already past, None when absent or unreadable."""
    if value is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return float(int(value))
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError, IndexError:
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - now).total_seconds())
