"""BR-015: four grounded parts, no answer key, no code; invalid output is refused, never shown."""

import dataclasses
import json

import pytest
from pydantic import ValidationError

from src.application.dto.evaluation import EvaluationEvidence, TestOutcome
from src.application.services.feedback import (
    CandidateFeedback,
    FeedbackProposal,
    accept_feedback,
    feedback_prompt,
)
from src.domain.exceptions.evaluation import EvaluationRejected, EvaluationRule
from src.domain.value_objects.report_scores import ReportScores
from tests.evaluation_fakes import (
    ANSWER_KEY,
    EXPECTED_SOLUTION,
    ScriptedTextModel,
    evidence,
    evidence_with_points,
    parse_structured,
)

pytestmark = pytest.mark.anyio

SCORES = ReportScores(technical_score=62, reasoning_score=71, independence_score=88)


def point(text: str, quote: str = "ROW_NUMBER() OVER") -> dict[str, str]:
    return {"text": text, "evidence": quote}


def proposal(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "strengths": [point("You picked a window function that returns one row per customer.")],
        "mistakes": [
            point("Ties on created_at are not broken deterministically.", "ORDER BY created_at DESC")
        ],
        "improvements": [point("Decide how ties are broken before choosing the ranking function.")],
        "recommendations": ["Study how ROW_NUMBER, RANK and DENSE_RANK treat ties."],
    }
    return body | overrides


async def review(body: dict[str, object] | str, case: EvaluationEvidence | None = None) -> CandidateFeedback:
    case = case or evidence()
    reply = body if isinstance(body, str) else json.dumps(body)
    prompt = feedback_prompt(case, SCORES)
    parsed = await parse_structured(ScriptedTextModel(reply), prompt.system, prompt.user, FeedbackProposal)
    return accept_feedback(parsed, case, ANSWER_KEY)


async def test_valid_feedback_has_the_four_parts() -> None:
    feedback = await review(proposal())

    assert [len(part) for part in (feedback.strengths, feedback.mistakes, feedback.improvements)] == [1, 1, 1]
    assert feedback.recommendations == ("Study how ROW_NUMBER, RANK and DENSE_RANK treat ties.",)


@pytest.mark.parametrize("part", ["strengths", "mistakes", "improvements", "recommendations"])
async def test_a_missing_part_is_refused(part: str) -> None:
    body = proposal()
    del body[part]

    with pytest.raises(ValidationError):
        await review(body)


@pytest.mark.parametrize("part", ["strengths", "recommendations"])
async def test_an_empty_part_is_refused(part: str) -> None:
    with pytest.raises(ValidationError):
        await review(proposal(**{part: []}))


async def test_a_perfect_assessment_gets_feedback_with_no_mistake_or_improvement() -> None:
    perfect = dataclasses.replace(evidence(), tests=TestOutcome(passed=5, total=5))

    feedback = await review(proposal(mistakes=[], improvements=[]), perfect)

    assert (feedback.mistakes, feedback.improvements) == ((), ())
    assert feedback.strengths
    assert feedback.recommendations


@pytest.mark.parametrize("part", ["mistakes", "improvements"])
async def test_with_a_failed_hidden_test_neither_part_may_be_empty(part: str) -> None:
    with pytest.raises(EvaluationRejected) as refused:
        await review(proposal(**{part: []}))
    assert (refused.value.part, refused.value.rule) == (f"feedback.{part}", EvaluationRule.MISSING_ENTRY)
    assert EvaluationRule.MISSING_ENTRY.regenerable


def test_the_feedback_is_asked_for_in_portuguese() -> None:
    assert "Brazilian Portuguese" in feedback_prompt(evidence(), SCORES).system


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
async def test_a_blank_entry_is_refused(blank: str) -> None:
    with pytest.raises(ValidationError):
        await review(proposal(recommendations=[blank]))


async def test_an_extra_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        await review(proposal(expected_solution="..."))


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Try this:\n```sql\nSELECT 1\n```", EvaluationRule.CODE_BLOCK),
        ("Try this:\n~~~\nwhatever\n~~~", EvaluationRule.CODE_BLOCK),
        ("Write SELECT customer_id, amount FROM ranked WHERE rn = 1 instead.", EvaluationRule.REWRITTEN_CODE),
        ("Add a tie-breaker: order by created_at desc, id desc.", EvaluationRule.ANSWER_KEY_LEAK),
        (
            "A hidden test covers customer 7 with two orders at the same instant.",
            EvaluationRule.ANSWER_KEY_LEAK,
        ),
        ("The expected rows: (7, 120.50), (9, 15.00) were not returned.", EvaluationRule.ANSWER_KEY_LEAK),
    ],
)
async def test_the_answer_key_and_code_never_reach_the_candidate(text: str, rule: EvaluationRule) -> None:
    with pytest.raises(EvaluationRejected) as refused:
        await review(proposal(improvements=[point(text)]))

    assert (refused.value.part, refused.value.rule) == ("feedback.improvements", rule)


async def test_a_leak_in_a_recommendation_is_refused_too() -> None:
    with pytest.raises(EvaluationRejected) as refused:
        await review(proposal(recommendations=["Use ORDER BY created_at DESC, id DESC."]))

    assert refused.value.rule is EvaluationRule.ANSWER_KEY_LEAK


async def test_an_entry_about_code_the_candidate_never_wrote_is_refused() -> None:
    with pytest.raises(EvaluationRejected) as refused:
        await review(proposal(mistakes=[point("The CTE is not needed.", "WITH ranked AS")]))

    assert (refused.value.part, refused.value.rule) == (
        "feedback.mistakes",
        EvaluationRule.UNGROUNDED_EVIDENCE,
    )


async def test_quoting_the_candidates_own_code_is_not_a_leak() -> None:
    # The quote shares text with the expected solution, but it is the candidate's own and verbatim.
    feedback = await review(proposal(strengths=[point("Good filter.", "FROM orders\nWHERE status = 'paid'")]))

    assert feedback.strengths[0].evidence == "FROM orders\nWHERE status = 'paid'"


def test_the_model_never_sees_the_answer_key() -> None:
    prompt = feedback_prompt(evidence(), SCORES)
    everything = (prompt.system + prompt.user).casefold()

    assert "id desc" not in everything
    assert "with ranked" not in everything
    assert all(test.casefold() not in everything for test in ANSWER_KEY.hidden_tests)
    assert EXPECTED_SOLUTION.casefold() not in everything


def test_br018_the_points_of_a_good_answer_never_reach_the_feedback_prompt() -> None:
    prompt = feedback_prompt(evidence_with_points(), SCORES)

    assert prompt == feedback_prompt(evidence(), SCORES)


def test_feedback_is_written_from_the_accepted_scores() -> None:
    facts = json.loads(feedback_prompt(evidence(), SCORES).user)["server_facts"]

    assert (facts["technical_score"], facts["reasoning_score"], facts["independence_score"]) == (62, 71, 88)


def test_no_feedback_before_the_interview_ends() -> None:
    with pytest.raises(EvaluationRejected):
        feedback_prompt(evidence(1), SCORES)


def test_feedback_carries_no_score_or_pass_decision() -> None:
    # Private feedback is not a second report: the scores live in ReportScores only (BR-007, BR-009).
    assert set(CandidateFeedback.__dataclass_fields__) == {
        "strengths",
        "mistakes",
        "improvements",
        "recommendations",
    }


async def test_naming_the_candidates_own_code_in_prose_is_not_a_leak() -> None:
    # "partition by customer_id order by created_at" is in the expected solution and in the candidate's code.
    feedback = await review(
        proposal(strengths=[point("Your partition by customer_id order by created_at is the right window.")])
    )

    assert feedback.strengths[0].text.startswith("Your partition")


async def test_an_extra_field_in_a_nested_entry_is_refused() -> None:
    entry = point("You picked a window function.") | {"severity": "low"}

    with pytest.raises(ValidationError):
        await review(proposal(strengths=[entry]))
