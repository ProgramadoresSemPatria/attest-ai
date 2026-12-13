"""BR-007: the AI proposes only reasoning and Independence; invalid or ungrounded output is never a score.

Technical competence is not the AI's: it comes from the hidden tests (`tests/test_score.py`)."""

import json
import math

import pytest
from pydantic import ValidationError

from src.application.services.certificate_issuance import IssuanceFacts
from src.application.services.grading import AiScores, GradingProposal, accept_grading, grading_prompt
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.policies.certificate_record import SCORE_MAX, SCORE_MIN
from src.domain.value_objects.report_scores import ReportScores
from tests.evaluation_fakes import (
    ANSWER_ONE,
    ANSWER_TWO,
    GOOD_ANSWER_POINTS,
    ProviderDown,
    ScriptedTextModel,
    evidence,
    evidence_with_points,
    parse_structured,
)

pytestmark = pytest.mark.anyio


def judgement(score: object = 80, quotes: tuple[str, ...] = ("ROW_NUMBER() OVER",)) -> dict[str, object]:
    return {"score": score, "evidence": list(quotes)}


def proposal(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "reasoning": judgement(70, ("ties on created_at must still yield one row",)),
        "independence": judgement(90, ("keeps refunds out",)),
    }
    return body | overrides


async def grade(body: dict[str, object] | str, turns: int = 2) -> AiScores:
    reply = body if isinstance(body, str) else json.dumps(body)
    model = ScriptedTextModel(reply)
    prompt = grading_prompt(evidence(turns))
    parsed = await parse_structured(model, prompt.system, prompt.user, GradingProposal)
    return accept_grading(parsed, evidence(turns))


async def test_valid_proposal_becomes_the_two_accepted_scores() -> None:
    scores = await grade(proposal())

    assert scores == AiScores(reasoning=70, independence=90)


async def test_a_technical_score_from_the_ai_is_refused() -> None:
    with pytest.raises(ValidationError):
        await grade(proposal(technical=judgement(85, ("WHERE status = 'paid'",))))


async def test_a_three_question_interview_is_graded_too() -> None:
    assert (await grade(proposal(), turns=3)).reasoning == 70


@pytest.mark.parametrize("score", [SCORE_MIN, SCORE_MAX])
async def test_bounds_are_accepted_as_is(score: int) -> None:
    scores = await grade(proposal(reasoning=judgement(score)))

    assert scores.reasoning == score


@pytest.mark.parametrize(
    "raw",
    [
        '{"score": 80.0, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": 8e1, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": true, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": "80", "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": null, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": NaN, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": Infinity, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": -1, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": 101, "evidence": ["ROW_NUMBER() OVER"]}',
        '{"evidence": ["ROW_NUMBER() OVER"]}',
        '{"score": 80}',
        '{"score": 80, "evidence": []}',
        '{"score": 80, "evidence": ["ROW_NUMBER() OVER"], "confidence": 0.9}',
    ],
)
async def test_a_malformed_score_is_refused_never_substituted_or_clamped(raw: str) -> None:
    body = json.dumps(proposal()).replace(json.dumps(proposal()["reasoning"]), raw)

    with pytest.raises(ValidationError):
        await grade(body)


@pytest.mark.parametrize("missing", ["reasoning", "independence"])
async def test_a_missing_score_is_refused(missing: str) -> None:
    body = proposal()
    del body[missing]

    with pytest.raises(ValidationError):
        await grade(body)


@pytest.mark.parametrize(
    "reply",
    ["", "not json", "[]", '{"technical": 85, "reasoning": 70, "independence": 90}', "```json\n{}\n```"],
)
async def test_output_outside_the_format_is_refused(reply: str) -> None:
    with pytest.raises(ValidationError):
        await grade(reply)


async def test_an_extra_top_level_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        await grade(proposal(final_score=95))


async def test_a_score_citing_text_the_candidate_never_wrote_is_refused() -> None:
    with pytest.raises(EvaluationRejected) as refused:
        await grade(proposal(reasoning=judgement(95, ("I benchmarked three window functions",))))

    assert (refused.value.part, refused.value.rule) == (
        "grading.reasoning",
        EvaluationRule.UNGROUNDED_EVIDENCE,
    )


async def test_evidence_may_be_re_indented_or_re_cased() -> None:
    scores = await grade(
        proposal(reasoning=judgement(85, ("row_number()   over (partition by customer_id",)))
    )

    assert scores.reasoning == 85


async def test_a_quote_of_a_question_or_a_pasted_snippet_does_not_ground_a_score() -> None:
    # Questions are the AI's; pasted snippets are forgeable telemetry (BR-005).
    # Neither is the candidate's work.
    with pytest.raises(EvaluationRejected):
        await grade(proposal(reasoning=judgement(70, ("Question 1?",))))


async def test_a_trivial_quote_grounds_nothing() -> None:
    with pytest.raises(ValidationError):
        await grade(proposal(reasoning=judgement(85, ("id",))))


@pytest.mark.parametrize("turns", [0, 1, 4])
def test_no_grading_before_the_interview_ends(turns: int) -> None:
    with pytest.raises(EvaluationRejected) as refused:
        grading_prompt(evidence(turns))

    assert refused.value.rule is EvaluationRule.INCOMPLETE_INTERVIEW


@pytest.mark.parametrize("turns", [1, 4])
def test_a_valid_proposal_is_refused_for_an_unfinished_interview(turns: int) -> None:
    parsed = GradingProposal.model_validate_json(json.dumps(proposal()))

    with pytest.raises(EvaluationRejected):
        accept_grading(parsed, evidence(turns))


async def test_provider_failure_produces_no_scores() -> None:
    model = ScriptedTextModel(ProviderDown())
    prompt = grading_prompt(evidence())

    with pytest.raises(ProviderDown):
        await parse_structured(model, prompt.system, prompt.user, GradingProposal)
    assert len(model.calls) == 1  # no regeneration loop here: retries and fallback are the platform's


async def test_the_scores_follow_the_evidence_not_a_fixed_value() -> None:
    low = await grade(proposal(reasoning=judgement(20, ("FROM orders",))))
    high = await grade(proposal(reasoning=judgement(95, ("FROM orders",))))

    assert (low.reasoning, high.reasoning) == (20, 95)


def test_the_prompt_carries_the_evidence_grading_needs() -> None:
    prompt = grading_prompt(evidence())
    document = json.loads(prompt.user)

    assert document["server_facts"] == {
        "track": "data_engineer",
        "challenge_statement": "Return the latest paid order per customer.",
        "hidden_tests_passed": 4,
        "hidden_tests_total": 5,
        "executions": 3,
        "hints_used": "not recorded",
    }
    candidate = document["candidate_content"]
    assert [turn["answer"] for turn in candidate["interview"]] == [ANSWER_ONE, ANSWER_TWO]
    assert candidate["telemetry"]["pasted_snippets"] == ["PARTITION BY customer_id"]


def test_br018_the_points_of_a_good_answer_reach_grading_with_their_question_only() -> None:
    document = json.loads(grading_prompt(evidence_with_points()).user)

    assert document["server_facts"]["good_answer_points"] == [
        {"question": "Question 2?", "points": list(GOOD_ANSWER_POINTS)}
    ]
    # The team wrote them: never among what the prompt tells the AI the candidate wrote.
    assert GOOD_ANSWER_POINTS[0] not in json.dumps(document["candidate_content"])


async def test_br018_a_quote_of_the_points_does_not_ground_a_score() -> None:
    case = evidence_with_points()
    body = proposal(reasoning=judgement(90, (GOOD_ANSWER_POINTS[0],)))

    with pytest.raises(EvaluationRejected) as refused:
        accept_grading(GradingProposal.model_validate_json(json.dumps(body)), case)

    assert refused.value.rule is EvaluationRule.UNGROUNDED_EVIDENCE


@pytest.mark.parametrize(
    ("field", "value", "rule"),
    [
        ("technical_score", 101, EvaluationRule.RANGE),
        ("reasoning_score", -1, EvaluationRule.RANGE),
        ("independence_score", True, EvaluationRule.TYPE),
        ("technical_score", 80.0, EvaluationRule.TYPE),
        ("technical_score", math.nan, EvaluationRule.TYPE),
        ("reasoning_score", "80", EvaluationRule.TYPE),
    ],
)
def test_report_scores_refuse_what_the_certificate_refuses(
    field: str, value: object, rule: EvaluationRule
) -> None:
    values: dict[str, object] = {"technical_score": 50, "reasoning_score": 50, "independence_score": 50} | {
        field: value
    }

    with pytest.raises(EvaluationRejected) as refused:
        ReportScores(**values)

    assert (refused.value.part, refused.value.rule) == (field, rule)


def test_report_scores_fit_the_certificate_fields_one_to_one() -> None:
    # Certificate invariant (BR-008, ADR 0004): three integer scores with the record's names and bounds.
    report = ReportScores.__dataclass_fields__
    facts = IssuanceFacts.__dataclass_fields__

    assert set(report) <= set(facts)
    assert all(report[name].type == facts[name].type for name in report)
