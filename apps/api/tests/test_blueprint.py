"""BR-002, ADR 0001: parts filled from Blueprints and a seed, and the Blueprint drawn for each part."""

from dataclasses import replace
from random import Random

import pytest

from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import (
    ChallengePart,
    HiddenDataset,
    SqlPartContent,
    TableColumn,
    TableData,
    TypeScriptPartContent,
)
from src.application.services.blueprint_selection import fill_part, select_blueprints
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.value_objects.track import Track

TABLES = [f"table_{n}" for n in range(100)]


def _orders_fill(rng: Random) -> ChallengePart:
    name = rng.choice(TABLES)
    columns = (TableColumn("v", "INTEGER"),)

    def table() -> TableData:
        return TableData(name, columns, tuple((str(rng.randint(1, 10_000)),) for _ in range(5)))

    return ChallengePart(
        statement=f"Total of {name}",
        starter_code=f"starter for {name}",
        expected_solution=f"solution for {name}",
        prepared_questions=(f"Why SUM on {name}?", "What happens with NULL?"),
        content=SqlPartContent(
            (table(),), (HiddenDataset("other rows", (table(),)),), row_order_matters=False
        ),
    )


def _blueprint(
    blueprint_id: str, part: int, track: Track = Track.DATA_ENGINEER, version: int = 1
) -> Blueprint:
    return Blueprint(blueprint_id=blueprint_id, track=track, part=part, version=version, fill=_orders_fill)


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


def test_same_seed_and_version_fill_the_same_part() -> None:
    blueprint = _blueprint("de-joins", 1)

    assert fill_part(blueprint, 1) == fill_part(blueprint, 1)


def test_two_seeds_fill_different_names_and_data() -> None:
    blueprint = _blueprint("de-joins", 1)

    first, second = fill_part(blueprint, 1), fill_part(blueprint, 2)

    assert first.statement != second.statement
    assert first.content != second.content


def test_a_new_blueprint_version_fills_a_new_part_from_the_same_seed() -> None:
    assert fill_part(_blueprint("de-joins", 1, version=1), 1) != fill_part(
        _blueprint("de-joins", 1, version=2), 1
    )


@pytest.mark.parametrize("questions", [(), ("Only one?",), ("1?", "2?", "3?")])
def test_a_part_needs_its_2_prepared_questions(questions: tuple[str, ...]) -> None:
    def fill(rng: Random) -> ChallengePart:
        return replace(_orders_fill(rng), prepared_questions=questions)

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, version=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, 1)


@pytest.mark.parametrize(
    "content",
    [
        SqlPartContent(visible_tables=(), hidden_datasets=(), row_order_matters=False),
        TypeScriptPartContent(files=(), visible_tests=(), hidden_tests=()),
    ],
)
def test_a_part_without_hidden_checks_is_refused(content: SqlPartContent | TypeScriptPartContent) -> None:
    def fill(rng: Random) -> ChallengePart:
        return replace(_orders_fill(rng), content=content)

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, version=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, 1)


# --- Drawing the Blueprint of each part -------------------------------------------------------------


def test_data_engineer_has_2_parts_and_full_stack_3_in_order() -> None:
    data = select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, 1)
    full_stack = select_blueprints(_catalog(), Track.FULL_STACK_ENGINEER, {}, 1)

    assert [b.part for b in data] == [1, 2]
    assert [b.blueprint_id for b in full_stack] == ["fs-api", "fs-react", "fs-hotfix"]


def test_a_blueprint_the_account_has_not_seen_comes_before_a_seen_one() -> None:
    seen = {"de-joins": 1, "de-window-ties": 1}

    for seed in range(4):
        chosen = select_blueprints(_catalog(), Track.DATA_ENGINEER, seen, seed)
        assert [b.blueprint_id for b in chosen] == ["de-aggregation", "de-window-nulls"]


def test_once_all_were_seen_the_one_seen_the_fewest_times_comes_back() -> None:
    seen = {"de-joins": 3, "de-aggregation": 2, "de-window-ties": 1, "de-window-nulls": 4}

    chosen = select_blueprints(_catalog(), Track.DATA_ENGINEER, seen, 1)

    assert [b.blueprint_id for b in chosen] == ["de-aggregation", "de-window-ties"]


def test_ties_are_broken_by_the_seed_the_same_way_every_time() -> None:
    first = select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, 1)

    assert select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, 1) == first


def test_ties_spread_over_every_blueprint_across_seeds() -> None:
    picked = {select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, n)[0].blueprint_id for n in range(50)}

    assert picked == {"de-joins", "de-aggregation"}


def test_each_part_is_drawn_on_its_own() -> None:
    drawn = {
        tuple(b.blueprint_id for b in select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, n))
        for n in range(100)
    }

    assert len(drawn) == 4  # every Blueprint of part 1 with every one of part 2


def test_a_part_with_no_blueprint_refuses_to_build_the_challenge() -> None:
    catalog = [b for b in _catalog() if b.blueprint_id != "fs-hotfix"]

    with pytest.raises(BlueprintCatalogError):
        select_blueprints(catalog, Track.FULL_STACK_ENGINEER, {}, 1)


def test_a_track_with_no_parts_defined_refuses_to_build_the_challenge() -> None:
    with pytest.raises(BlueprintCatalogError):
        select_blueprints(_catalog(), Track.AI_ENGINEER, {}, 1)
