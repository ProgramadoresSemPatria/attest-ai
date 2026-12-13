"""Which parts a submission answered, and how many questions its interview asks (BR-006)."""

# Answered parts -> questions: 1 gives 2, 2 or 3 give 3. No answered part: no interview.
_QUESTIONS = {1: 2, 2: 3, 3: 3}
MAX_QUESTIONS = 3


def is_answered(code: str, starter_code: str) -> bool:
    """A part is answered when its code is not blank and differs from the starter code (spacing at the ends
    aside, so a stray newline does not count as an answer)."""
    written = code.strip()
    return bool(written) and written != starter_code.strip()


def questions_for(answered_parts: int) -> int:
    """The fixed number of questions; 0 when no part was answered (the assessment ends, not passed)."""
    if answered_parts < 1:
        return 0
    return _QUESTIONS[min(answered_parts, MAX_QUESTIONS)]
