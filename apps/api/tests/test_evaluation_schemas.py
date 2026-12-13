"""Every model-output schema, nested ones included, is strict and forbids unknown fields (BR-007)."""

import typing
from collections.abc import Iterator

import pytest
from pydantic import BaseModel

from src.application.services.feedback import FeedbackProposal
from src.application.services.grading import GradingProposal
from src.application.services.interview import QuestionProposal
from src.domain.exceptions.evaluation import EvaluationRule

ROOTS = (GradingProposal, FeedbackProposal, QuestionProposal)


def models_in(annotation: object) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
        for field in annotation.model_fields.values():
            yield from models_in(field.annotation)
    for argument in typing.get_args(annotation):
        yield from models_in(argument)


ALL_MODELS = sorted({model for root in ROOTS for model in models_in(root)}, key=lambda model: model.__name__)


def test_the_walk_reaches_the_nested_schemas() -> None:
    assert {model.__name__ for model in ALL_MODELS} == {
        "GradingProposal",
        "ScoreJudgement",
        "FeedbackProposal",
        "FeedbackPoint",
        "QuestionProposal",
        "QuestionDraft",
    }


@pytest.mark.parametrize("model", ALL_MODELS, ids=lambda model: model.__name__)
def test_each_schema_is_strict_frozen_and_closed(model: type[BaseModel]) -> None:
    assert model.model_config.get("extra") == "forbid"
    assert model.model_config.get("strict") is True
    assert model.model_config.get("frozen") is True


def test_only_model_failures_are_regenerable() -> None:
    caller = {rule for rule in EvaluationRule if not rule.regenerable}

    assert caller == {
        EvaluationRule.TYPE,
        EvaluationRule.RANGE,
        EvaluationRule.INCOMPLETE_INTERVIEW,
        EvaluationRule.INTERVIEW_OVER,
    }
