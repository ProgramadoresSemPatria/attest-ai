"""Clock helpers shared by every layer: standard library only, so even the domain may import them."""

from datetime import UTC, datetime, timedelta

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MICROSECOND = timedelta(microseconds=1)


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Attach UTC to a naive value. SQLite (tests) drops the time zone; stored values are always UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def to_micros(value: datetime) -> int:
    """Exact integer microseconds since the epoch: a float timestamp would round."""
    return (value - _EPOCH) // _MICROSECOND


def from_micros(value: int) -> datetime:
    return _EPOCH + value * _MICROSECOND
