from enum import StrEnum


class Track(StrEnum):
    """The area an assessment certifies (BR-001).

    The values are part of the canonical certificate record (ADR 0004): they never change or disappear while
    certificate format v1 exists. A label shown on screen may change; the value may not.
    """

    DATA_ENGINEER = "data_engineer"
    AI_ENGINEER = "ai_engineer"
    FULL_STACK_ENGINEER = "full_stack_engineer"
