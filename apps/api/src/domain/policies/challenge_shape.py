"""The shape of a generated challenge: parts per track, prepared questions per part, the SQL column types.

A track missing from `PARTS_PER_TRACK` has no challenge yet: generating one for it is refused before any AI
call.
"""

from collections.abc import Mapping
from types import MappingProxyType

from src.domain.value_objects.track import Track

PARTS_PER_TRACK: Mapping[Track, int] = MappingProxyType(
    {
        Track.DATA_ENGINEER: 2,
        Track.FULL_STACK_ENGINEER: 3,
    }
)

# Questions the Socratic interview, after the test, asks about each part.
PREPARED_QUESTIONS_PER_PART = 2

# The DuckDB types a generated table column may have; its cells arrive as text and are cast to this type.
SQL_COLUMN_TYPES: tuple[str, ...] = (
    "INTEGER",
    "BIGINT",
    "DOUBLE",
    "DECIMAL(18,2)",
    "VARCHAR",
    "BOOLEAN",
    "DATE",
    "TIMESTAMP",
)


def generates_challenge(track: Track) -> bool:
    """Whether the track has a challenge shape; AI Engineer has none until it is mapped."""
    return track in PARTS_PER_TRACK
