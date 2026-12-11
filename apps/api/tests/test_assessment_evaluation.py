"""The evaluation steps through the AI platform's real validation loop (BR-006, BR-007, BR-015, ADR 0001).

A semantic refusal is invalid output: the platform discards it and asks again within its retries, and the
fallback to the next provider follows. No live provider: scripted `TextModel`s stand in for both.
"""

import dataclasses
import json
import logging
from collections.abc import Callable

import pytest

from src.application.ports.ai import AiOutputRejected, AiUnavailable, ModelsFor, TextModel
from src.application.services import ai_output
from src.application.services.grading import GradingProposal
from src.application.use_cases.assessment_evaluation import AssessmentEvaluation, regenerating
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.value_objects.report_scores import ReportScores
from src.main import build_ai, preference_order
from tests.conftest import make_settings
from tests.evaluation_fakes import ANSWER_KEY, ScriptedTextModel, evidence

pytestmark = pytest.mark.anyio

GROUNDED = ["keeps refunds out"]


def grading(score: int = 70, quotes: list[str] = GROUNDED) -> str:
    judgement = {"score": score, "evidence": quotes}
    return json.dumps({"technical": judgement, "reasoning": judgement, "independence": judgement})


UNGROUNDED = grading(100, ["I benchmarked three window functions"])
QUESTION = json.dumps(
    {
        "question": {
            "text": "Why filter paid orders there?",
            "line_start": 4,
            "line_end": 4,
            "snippet": "WHERE status",
        }
    }
)
FEEDBACK_POINT = {"text": "You filter early.", "evidence": "keeps refunds out"}
FEEDBACK = {
    "strengths": [FEEDBACK_POINT],
    "mistakes": [FEEDBACK_POINT],
    "improvements": [FEEDBACK_POINT],
    "recommendations": ["Study how window functions treat ties."],
}


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_output, "RETRY_DELAYS", (0.0, 0.0))


def only(*models: TextModel) -> ModelsFor:
    return lambda _assessment: list(models)


def evaluation(*models: TextModel) -> AssessmentEvaluation:
    return AssessmentEvaluation(questions=only(*models), grading=only(*models), feedback=only(*models))


async def test_ungrounded_scores_are_requested_again_and_never_kept() -> None:
    model = ScriptedTextModel(UNGROUNDED, grading(70))

    scores = await evaluation(model).grade("a-1", evidence())

    assert scores == ReportScores(technical_score=70, reasoning_score=70, independence_score=70)
    assert len(model.calls) == 2


async def test_output_that_stays_ungrounded_ends_in_no_score() -> None:
    model = ScriptedTextModel(UNGROUNDED, UNGROUNDED, UNGROUNDED)

    with pytest.raises(AiUnavailable):
        await evaluation(model).grade("a-1", evidence())

    assert len(model.calls) == 3  # the platform's bound: the first request and at most 2 more (ADR 0001)


async def test_the_next_provider_answers_when_the_first_stays_ungrounded() -> None:
    first = ScriptedTextModel(UNGROUNDED, UNGROUNDED, UNGROUNDED)
    second = ScriptedTextModel(grading(55))

    scores = await evaluation(first, second).grade("a-1", evidence())

    assert scores.technical_score == 55


@pytest.mark.parametrize("turns", [0, 1, 4])
async def test_a_caller_error_makes_no_request(turns: int) -> None:
    model = ScriptedTextModel()

    with pytest.raises(EvaluationRejected) as refused:
        await evaluation(model).grade("a-1", evidence(turns))

    assert refused.value.rule is EvaluationRule.INCOMPLETE_INTERVIEW
    assert model.calls == []


async def test_an_ended_interview_asks_no_question() -> None:
    model = ScriptedTextModel()

    with pytest.raises(EvaluationRejected):
        await evaluation(model).next_question("a-1", evidence(3), ANSWER_KEY)

    assert model.calls == []


async def test_an_early_end_is_requested_again_as_a_question() -> None:
    model = ScriptedTextModel('{"question": null}', QUESTION)
    no_turns = dataclasses.replace(evidence(), turns=(), telemetry=None)

    question = await evaluation(model).next_question("a-1", no_turns, ANSWER_KEY)

    assert question is not None
    assert question.citation.line_start == 4
    assert len(model.calls) == 2


async def test_feedback_that_leaks_the_answer_key_is_requested_again() -> None:
    leak = FEEDBACK | {"recommendations": ["Use ORDER BY created_at DESC, id DESC."]}
    model = ScriptedTextModel(json.dumps(leak), json.dumps(FEEDBACK))
    scores = ReportScores(technical_score=60, reasoning_score=60, independence_score=60)

    feedback = await evaluation(model).write_feedback("a-1", evidence(), scores, ANSWER_KEY)

    assert feedback.recommendations == ("Study how window functions treat ties.",)
    assert len(model.calls) == 2


async def test_a_refusal_logs_neither_the_output_nor_the_candidate_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    model = ScriptedTextModel(UNGROUNDED, grading(70))

    with caplog.at_level(logging.DEBUG):
        await evaluation(model).grade("a-1", evidence())

    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "benchmarked" not in logged
    assert "refunds" not in logged


def test_adr0001_groq_asks_first_and_gemini_grades_first() -> None:
    assert preference_order(["gemini", "groq"], first="groq") == ["groq", "gemini"]
    assert preference_order(["gemini", "groq"], first="gemini") == ["gemini", "groq"]
    assert preference_order(["gemini"], first="groq") == ["gemini"]


async def test_build_ai_wires_the_evaluation_use_case() -> None:
    settings = make_settings(gemini_api_key="k", gemini_model="m", redis_url="redis://127.0.0.1:1")

    _, evaluation_case, _, closers = build_ai(settings)

    assert isinstance(evaluation_case, AssessmentEvaluation)
    for close in closers:
        await close()


# --- The check handed to the platform ------------------------------------------------------------------


def test_only_model_side_refusals_become_regeneration() -> None:
    def refuse(rule: EvaluationRule) -> Callable[[GradingProposal], object]:
        def accept(_: GradingProposal) -> object:
            raise EvaluationRejected("interview.question.snippet_mismatch", rule)

        return accept

    proposal = GradingProposal.model_validate_json(grading(70))

    with pytest.raises(AiOutputRejected) as rejected:
        regenerating(GradingProposal, refuse(EvaluationRule.UNGROUNDED_EVIDENCE))(proposal)
    assert rejected.value.reason == "interview_question_snippet_mismatch__ungrounded_evidence"

    with pytest.raises(EvaluationRejected):
        regenerating(GradingProposal, refuse(EvaluationRule.INTERVIEW_OVER))(proposal)


def test_every_regenerable_rule_gives_a_valid_reason_for_every_part() -> None:
    parts = ["grading.independence", "feedback.recommendations", "interview.question.lines_out_of_range"]
    proposal = GradingProposal.model_validate_json(grading(70))
    for part in parts:
        for rule in (rule for rule in EvaluationRule if rule.regenerable):

            def accept(_: GradingProposal, part: str = part, rule: EvaluationRule = rule) -> object:
                raise EvaluationRejected(part, rule)

            with pytest.raises(AiOutputRejected) as rejected:
                regenerating(GradingProposal, accept)(proposal)
            assert len(rejected.value.reason) <= 63
