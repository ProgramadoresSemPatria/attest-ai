"""The pure steps between a submission and its grade (BR-004, BR-006, BR-007, BR-018).

What the use case needs and can test without storage: running every part's tests at once, the next prepared
question when no AI answers, and the evidence the AI reads, built only from what the server stored.
"""

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from src.application.dto.assessment import PartSubmission, QuestionSource, StoredAssessment, StoredTurn
from src.application.dto.challenge import ChallengePart, GeneratedChallenge, SqlPartContent
from src.application.dto.evaluation import AnswerKey, EvaluationEvidence, InterviewTurn
from src.application.ports.execution import CodeExecutor, SqlExecutor
from src.application.services.part_tests import run_part_tests
from src.application.services.submission_document import (
    answer_key_texts,
    answered_codes,
    challenge_text,
    submitted_document,
)
from src.domain.policies.interview_length import is_answered


def hidden_total(part: ChallengePart) -> int:
    content = part.content
    return len(content.hidden_datasets if isinstance(content, SqlPartContent) else content.hidden_tests)


async def run_submission(
    sql: SqlExecutor, sandbox: CodeExecutor | None, challenge: GeneratedChallenge, codes: Sequence[str]
) -> tuple[PartSubmission, ...]:
    """Every answered part's tests, the parts at the same time (BR-004).

    An unanswered part is not run and passes none of its hidden tests. Raises `ChallengeDefect` or
    `ExecutionBusy` when any part could not be decided: then nothing about the submission was decided, and
    the caller stores nothing.
    """

    async def one(part: ChallengePart, code: str) -> PartSubmission:
        if not is_answered(code, part.starter_code):
            return PartSubmission(
                code=code,
                answered=False,
                visible_pass=False,
                visible_error=None,
                hidden_passed=0,
                hidden_total=hidden_total(part),
            )
        result = await run_part_tests(sql, sandbox, part, code)
        return PartSubmission(
            code=code,
            answered=True,
            visible_pass=result.visible_pass,
            visible_error=result.visible_error,
            hidden_passed=result.hidden_total - result.hidden_failed,
            hidden_total=result.hidden_total,
        )

    outcomes = await asyncio.gather(
        *(one(part, code) for part, code in zip(challenge.parts, codes, strict=True)), return_exceptions=True
    )
    parts: list[PartSubmission] = []
    for outcome in outcomes:
        if isinstance(outcome, BaseException):  # ChallengeDefect, ExecutionBusy or a bug: nothing decided
            raise outcome
        parts.append(outcome)
    return tuple(parts)


@dataclass(frozen=True, slots=True, kw_only=True)
class PreparedQuestion:
    part: int
    text: str


def next_prepared(
    challenge: GeneratedChallenge, answered: Sequence[int], turns: Sequence[StoredTurn]
) -> PreparedQuestion | None:
    """The next prepared question of an answered part (BR-006): one for each part before a second one for
    any, counting every question already about that part; never one already asked. None when none is left.
    """
    about = Counter(turn.part for turn in turns)
    asked = {(turn.part, turn.question) for turn in turns}
    for part in sorted(answered, key=lambda number: (about[number], number)):
        for text in challenge.parts[part - 1].prepared_questions:
            if (part, text) not in asked:
                return PreparedQuestion(part=part, text=text)
    return None


def _answer_points(challenge: GeneratedChallenge, turn: StoredTurn) -> tuple[str, ...]:
    """The points a good answer to this turn covers (BR-018); none for a question or a part the AI wrote."""
    if turn.source is not QuestionSource.PREPARED:
        return ()
    part = challenge.parts[turn.part - 1]
    # Not strict: a part the AI wrote has questions and no points.
    return dict(zip(part.prepared_questions, part.answer_points, strict=False)).get(turn.question, ())


def evaluation_evidence(assessment: StoredAssessment) -> EvaluationEvidence:
    """What the AI steps read, built only from what the server stored (BR-004).

    No expected solution and no hidden test; a turn's `answer_points` are for the grading prompt only.
    """
    submission = assessment.submission
    challenge = assessment.challenge
    if submission is None or challenge is None:
        raise ValueError("evidence needs a stored submission")
    return EvaluationEvidence(
        track=assessment.track,
        challenge_statement=challenge_text(challenge),
        submitted_code=submitted_document(answered_codes(submission.codes, submission.answered_parts)),
        tests=submission.tests,
        executions=submission.executions,
        hints_used=None,  # D-05: hints are not offered in the PoC
        telemetry=submission.telemetry,
        turns=tuple(
            InterviewTurn(
                question=turn.question,
                answer=turn.answer,
                citation=turn.citation,
                answer_points=_answer_points(challenge, turn),
            )
            for turn in assessment.turns
            if turn.answer is not None
        ),
    )


def answer_key(challenge: GeneratedChallenge) -> AnswerKey:
    expected, hidden = answer_key_texts(challenge)
    return AnswerKey(expected_solution=expected, hidden_tests=hidden)
