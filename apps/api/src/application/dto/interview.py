from dataclasses import dataclass, field

from src.domain.policies.question_check import paste_lines
from src.domain.value_objects.track import Track


@dataclass(frozen=True, slots=True, kw_only=True)
class PartEvidence:
    """What the interview may see of one submitted part (BR-006): never the expected solution or a hidden
    test's name, input or expected output (BR-002), only whether the visible tests pass and how many hidden
    tests failed. `code` and `pasted` are candidate content (BR-007)."""

    part: int
    statement: str = field(repr=False)
    code: str = field(repr=False)
    visible_tests_pass: bool
    hidden_tests_failed: int
    pasted: tuple[str, ...] = field(default=(), repr=False)
    prepared_questions: tuple[str, ...] = field(default=(), repr=False)

    @property
    def paste_ranges(self) -> tuple[tuple[int, int], ...]:
        """The lines of the submitted code that still hold a pasted snippet (BR-005)."""
        found = (paste_lines(self.code, snippet) for snippet in self.pasted)
        return tuple(lines for lines in found if lines is not None)


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewContext:
    """A submitted assessment as the interview sees it, with the editor telemetry (BR-005)."""

    track: Track
    parts: tuple[PartEvidence, ...]
    tab_switches: int
    seconds_spent: int

    def evidence(self, part: int) -> PartEvidence:
        return next(evidence for evidence in self.parts if evidence.part == part)

    @property
    def part_code(self) -> dict[int, str]:
        return {evidence.part: evidence.code for evidence in self.parts}

    @property
    def paste_parts(self) -> frozenset[int]:
        return frozenset(evidence.part for evidence in self.parts if evidence.paste_ranges)
