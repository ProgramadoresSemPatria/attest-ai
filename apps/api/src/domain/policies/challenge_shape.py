"""The shape of a generated challenge: parts, questions, hidden checks and SQL column types."""

from collections.abc import Mapping
from types import MappingProxyType

from src.domain.value_objects.track import Track

PARTS_PER_TRACK: Mapping[Track, int] = MappingProxyType(
    {
        Track.DATA_ENGINEER: 2,
        Track.AI_ENGINEER: 2,
        Track.FULL_STACK_ENGINEER: 3,
    }
)

# Questions the Socratic interview, after the test, asks about each part.
PREPARED_QUESTIONS_PER_PART = 2

# Hidden datasets or test files. A part is solved from 75% of its hidden tests (BR-007): with fewer than 4,
# one failing test would still undo the whole part.
MIN_HIDDEN_CHECKS_PER_PART = 4

# The module the candidate edits in a code part; tests and read-only files import it by this path.
TYPESCRIPT_SOLUTION_MODULE = "solution.ts"
PYTHON_SOLUTION_MODULE = "solution.py"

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
