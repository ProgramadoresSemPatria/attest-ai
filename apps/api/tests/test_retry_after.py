"""`Retry-After`: whole seconds or an HTTP-date; anything else is ignored."""

from datetime import UTC, datetime

import pytest

from src.infrastructure.ai.retry_after import retry_after_seconds

NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("0", 0.0),
        ("7", 7.0),
        (" 120 ", 120.0),
        ("Thu, 10 Dec 2026 12:00:30 GMT", 30.0),
        ("Thu, 10 Dec 2026 11:59:00 GMT", 0.0),
    ],
)
def test_readable_values(value: str, seconds: float) -> None:
    assert retry_after_seconds(value, now=NOW) == seconds


@pytest.mark.parametrize(
    "value",
    [None, "", "-1", "1.5", "soon", "٣", "Thu, 10 Dec 2026 12:00:30 -0000", "Thu, 99 Foo 2026 12:00:30 GMT"],
)
def test_unreadable_values_count_as_absent(value: str | None) -> None:
    assert retry_after_seconds(value, now=NOW) is None
