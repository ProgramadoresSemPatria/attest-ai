"""BR-002, BR-018, ADR 0007: parts filled from Blueprints and a seed, and the Blueprint picked per part."""

from random import Random

import pytest

from src.domain.entities.blueprint import Blueprint, FilledPart
from src.domain.exceptions.blueprint import BlueprintCatalogError, InvalidFilledPart
from src.domain.policies.blueprint_selection import PARTS_PER_TRACK, fill_part, select_blueprints
from src.domain.value_objects.track import Track

TABLES = [f"table_{n}" for n in range(100)]


def _orders_fill(rng: Random) -> FilledPart:
    table = rng.choice(TABLES)
    rows = [rng.randint(1, 10_000) for _ in range(5)]
    return FilledPart(
        statement=f"Total of {table}",
        visible_files={"data.sql": f"CREATE TABLE {table} (v INT); -- {rows}"},
        visible_tests={"visible.sql": f"SELECT {rows[0]}"},
        hidden_tests={"hidden.sql": f"SELECT {sum(rows)}"},
        expected_solution={"solution.sql": f"sum of v in {table}"},
        prepared_questions=(f"Why SUM on {table}?", "What happens with NULL?"),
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

    assert fill_part(blueprint, "seed-1") == fill_part(blueprint, "seed-1")


def test_two_seeds_fill_different_names_and_data() -> None:
    blueprint = _blueprint("de-joins", 1)

    first, second = fill_part(blueprint, "seed-1"), fill_part(blueprint, "seed-2")

    assert first.statement != second.statement
    assert first.visible_files != second.visible_files


def test_a_new_blueprint_version_fills_a_new_part_from_the_same_seed() -> None:
    assert fill_part(_blueprint("de-joins", 1, version=1), "seed-1") != fill_part(
        _blueprint("de-joins", 1, version=2), "seed-1"
    )


def test_the_expected_solution_and_hidden_tests_stay_out_of_the_repr() -> None:
    part = fill_part(_blueprint("de-joins", 1), "seed-1")

    shown = repr(part)

    assert "solution.sql" not in shown
    assert "hidden.sql" not in shown


@pytest.mark.parametrize("questions", [(), ("Only one?",), ("1?", "2?", "3?", "4?")])
def test_a_part_needs_2_to_3_prepared_questions(questions: tuple[str, ...]) -> None:
    def fill(rng: Random) -> FilledPart:
        part = _orders_fill(rng)
        return FilledPart(
            statement=part.statement,
            visible_files=part.visible_files,
            visible_tests=part.visible_tests,
            hidden_tests=part.hidden_tests,
            expected_solution=part.expected_solution,
            prepared_questions=questions,
        )

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, version=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, "seed-1")


def test_a_part_without_hidden_tests_is_refused() -> None:
    def fill(rng: Random) -> FilledPart:
        part = _orders_fill(rng)
        return FilledPart(
            statement=part.statement,
            visible_files=part.visible_files,
            visible_tests=part.visible_tests,
            hidden_tests={},
            expected_solution=part.expected_solution,
            prepared_questions=part.prepared_questions,
        )

    blueprint = Blueprint(blueprint_id="bad", track=Track.DATA_ENGINEER, part=1, version=1, fill=fill)

    with pytest.raises(InvalidFilledPart):
        fill_part(blueprint, "seed-1")


# --- Picking the Blueprint of each part -------------------------------------------------------------


def test_data_engineer_has_2_parts_and_full_stack_3_in_order() -> None:
    data = select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, "seed-1")
    full_stack = select_blueprints(_catalog(), Track.FULL_STACK_ENGINEER, {}, "seed-1")

    assert [b.part for b in data] == [1, 2]
    assert [b.blueprint_id for b in full_stack] == ["fs-api", "fs-react", "fs-hotfix"]
    assert PARTS_PER_TRACK[Track.FULL_STACK_ENGINEER] == 3


def test_a_blueprint_the_account_has_not_seen_comes_before_a_seen_one() -> None:
    seen = {"de-joins": 1, "de-window-ties": 1}

    for seed in ("a", "b", "c", "d"):
        chosen = select_blueprints(_catalog(), Track.DATA_ENGINEER, seen, seed)
        assert [b.blueprint_id for b in chosen] == ["de-aggregation", "de-window-nulls"]


def test_once_all_were_seen_the_one_seen_the_fewest_times_comes_back() -> None:
    seen = {"de-joins": 3, "de-aggregation": 2, "de-window-ties": 1, "de-window-nulls": 4}

    chosen = select_blueprints(_catalog(), Track.DATA_ENGINEER, seen, "seed-1")

    assert [b.blueprint_id for b in chosen] == ["de-aggregation", "de-window-ties"]


def test_ties_are_broken_by_the_seed_the_same_way_every_time() -> None:
    first = select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, "seed-1")

    assert select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, "seed-1") == first


def test_ties_spread_over_every_blueprint_across_seeds() -> None:
    picked = {
        select_blueprints(_catalog(), Track.DATA_ENGINEER, {}, f"seed-{n}")[0].blueprint_id for n in range(50)
    }

    assert picked == {"de-joins", "de-aggregation"}


def test_a_part_with_no_blueprint_refuses_to_build_the_challenge() -> None:
    catalog = [b for b in _catalog() if b.blueprint_id != "fs-hotfix"]

    with pytest.raises(BlueprintCatalogError):
        select_blueprints(catalog, Track.FULL_STACK_ENGINEER, {}, "seed-1")


def test_a_track_with_no_parts_defined_refuses_to_build_the_challenge() -> None:
    with pytest.raises(BlueprintCatalogError):
        select_blueprints(_catalog(), Track.AI_ENGINEER, {}, "seed-1")
