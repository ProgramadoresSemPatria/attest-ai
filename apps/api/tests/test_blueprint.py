"""BR-002, ADR 0001: parts filled from Blueprints and a seed, and the Blueprint drawn for each part."""

from dataclasses import replace
from random import Random

import pytest

from src.application.dto.blueprint import Blueprint, BlueprintCatalog
from src.application.dto.challenge import (
    ChallengePart,
    HiddenDataset,
    SqlPartContent,
    TableColumn,
    TableData,
    TypeScriptPartContent,
)
from src.application.services.blueprint_selection import fill_challenge, fill_part, select_blueprints
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.value_objects.track import Track

TABLES = [f"table_{n}" for n in range(100)]


def orders_fill(rng: Random) -> ChallengePart:
    name = rng.choice(TABLES)
    columns = (TableColumn("v", "INTEGER"),)

    def table() -> TableData:
        return TableData(name, columns, tuple((str(rng.randint(1, 10_000)),) for _ in range(5)))

    return ChallengePart(
        statement=f"Total of {name}",
        starter_code=f"starter for {name}",
        expected_solution=f"solution for {name}",
        prepared_questions=(f"Why SUM on {name}?", "What happens with NULL?"),
        answer_points=(("SUM adds the column",), ("SUM skips NULL", "COALESCE gives 0 instead")),
        content=SqlPartContent(
            (table(),),
            tuple(HiddenDataset(f"rows {n}", (table(),)) for n in range(4)),
            row_order_matters=False,
        ),
    )


def _blueprint(blueprint_id: str, part: int, track: Track = Track.DATA_ENGINEER) -> Blueprint:
    return Blueprint(blueprint_id=blueprint_id, track=track, part=part, fill=orders_fill)


def _catalog() -> list[Blueprint]:
    return [
        _blueprint("de-joins", 1),
        _blueprint("de-aggregation", 1),
        _blueprint("de-window-ties", 2),
        _blueprint("de-window-nulls", 2),
        _blueprint("fs-api", 1, Track.FULL_STACK_ENGINEER),
        _blueprint("fs-react", 2, Track.FULL_STACK_ENGINEER),
        _blueprint("fs-hotfix", 3, Track.FULL_STACK_ENGINEER),
    ]


# --- Filling a part ---------------------------------------------------------------------------------


def test_the_same_seed_fills_the_same_part() -> None:
    blueprint = _blueprint("de-joins", 1)

    assert fill_part(blueprint, 1) == fill_part(blueprint, 1)


def test_two_seeds_fill_different_names_and_data() -> None:
    blueprint = _blueprint("de-joins", 1)

    first, second = fill_part(blueprint, 1), fill_part(blueprint, 2)

    assert first.statement != second.statement
    assert first.content != second.content


@pytest.mark.parametrize("questions", [(), ("Only one?",), ("1?", "2?", "3?")])
def test_a_part_needs_its_2_prepared_questions(questions: tuple[str, ...]) -> None:
    def fill(rng: Random) -> ChallengePart:
        return replace(orders_fill(rng), prepared_questions=questions)

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, 1)


@pytest.mark.parametrize(
    "content",
    [
        SqlPartContent((), hidden_datasets=(HiddenDataset("same", ()),) * 3, row_order_matters=False),
        TypeScriptPartContent(files=(), visible_tests=(), hidden_tests=()),
    ],
)
def test_a_part_with_fewer_than_4_hidden_checks_is_refused(
    content: SqlPartContent | TypeScriptPartContent,
) -> None:
    def fill(rng: Random) -> ChallengePart:
        return replace(orders_fill(rng), content=content)

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, 1)


@pytest.mark.parametrize(
    "points", [(), (("only the first",),), (("a",), ()), (("a",), ("",)), (("a",), ("b",), ("c",))]
)
def test_br018_each_prepared_question_needs_the_points_of_a_good_answer(
    points: tuple[tuple[str, ...], ...],
) -> None:
    def fill(rng: Random) -> ChallengePart:
        return replace(orders_fill(rng), answer_points=points)

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, 1)


# --- Drawing the Blueprint of each part -------------------------------------------------------------


def test_data_engineer_has_2_parts_and_full_stack_3_in_order() -> None:
    data = select_blueprints(_catalog(), Track.DATA_ENGINEER, 1)
    full_stack = select_blueprints(_catalog(), Track.FULL_STACK_ENGINEER, 1)

    assert [b.part for b in data] == [1, 2]
    assert [b.blueprint_id for b in full_stack] == ["fs-api", "fs-react", "fs-hotfix"]


def test_the_same_seed_draws_the_same_blueprints() -> None:
    first = select_blueprints(_catalog(), Track.DATA_ENGINEER, 1)

    assert select_blueprints(_catalog(), Track.DATA_ENGINEER, 1) == first


def test_every_blueprint_is_drawn_across_seeds() -> None:
    picked = {select_blueprints(_catalog(), Track.DATA_ENGINEER, n)[0].blueprint_id for n in range(50)}

    assert picked == {"de-joins", "de-aggregation"}


def test_each_part_is_drawn_on_its_own() -> None:
    drawn = {
        tuple(b.blueprint_id for b in select_blueprints(_catalog(), Track.DATA_ENGINEER, n))
        for n in range(100)
    }

    assert len(drawn) == 4  # every Blueprint of part 1 with every one of part 2


def test_a_part_with_no_blueprint_refuses_to_build_the_challenge() -> None:
    catalog = [b for b in _catalog() if b.blueprint_id != "fs-hotfix"]

    with pytest.raises(BlueprintCatalogError):
        select_blueprints(catalog, Track.FULL_STACK_ENGINEER, 1)


def test_a_track_with_no_blueprint_refuses_to_build_the_challenge() -> None:
    with pytest.raises(BlueprintCatalogError):
        select_blueprints(_catalog(), Track.AI_ENGINEER, 1)


# --- The whole challenge ----------------------------------------------------------------------------


def _scenario(rng: Random) -> str:
    return f"Company {rng.randint(1, 1_000_000)}"


def test_br002_a_filled_challenge_names_its_blueprints_and_comes_whole_from_the_seed() -> None:
    catalog = BlueprintCatalog(blueprints=tuple(_catalog()), scenarios={Track.DATA_ENGINEER: _scenario})

    challenge = fill_challenge(catalog, Track.DATA_ENGINEER, 7)

    drawn = select_blueprints(catalog.blueprints, Track.DATA_ENGINEER, 7)
    assert challenge == fill_challenge(catalog, Track.DATA_ENGINEER, 7)
    assert (challenge.track, challenge.seed) == (Track.DATA_ENGINEER, 7)
    assert challenge.blueprint_ids == tuple(blueprint.blueprint_id for blueprint in drawn)
    assert challenge.parts == tuple(fill_part(blueprint, 7) for blueprint in drawn)
    assert challenge.scenario != fill_challenge(catalog, Track.DATA_ENGINEER, 8).scenario


def test_br002_a_track_with_no_scenario_refuses_to_build_the_challenge() -> None:
    catalog = BlueprintCatalog(blueprints=tuple(_catalog()), scenarios={})
    with pytest.raises(BlueprintCatalogError):
        fill_challenge(catalog, Track.DATA_ENGINEER, 1)
