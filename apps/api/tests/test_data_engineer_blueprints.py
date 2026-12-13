"""BR-002, BR-018: the Data Engineer Blueprints, filled from several seeds and run on real DuckDB."""

import asyncio
from collections.abc import Sequence
from dataclasses import asdict
from functools import cache

import pytest

from src.application.blueprints.catalog import CATALOG
from src.application.dto.challenge import ChallengePart, GeneratedChallenge, SqlPartContent, TableData
from src.application.ports.execution import ExecutionFailed, ExecutionFailure, ExecutionResult
from src.application.services.blueprint_selection import fill_challenge
from src.application.services.sql_part_tests import PartTestResults, run_sql_part_tests
from src.domain.entities.report import PartResult
from src.domain.policies.score import is_solved
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_challenge import DataEngineerChallengePayload
from src.infrastructure.execution import duckdb_runner
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from src.main import with_blueprints
from tests.conftest import make_settings

SEEDS = range(10)
MISTAKE_SEEDS = range(3)  # each one runs every mistake on every dataset


class InProcessSql:
    """The real runner without its child process, which is slow to start: only the team's SQL comes here."""

    async def run(self, tables: Sequence[TableData], query: str) -> ExecutionResult:
        return self._answer(tuple(tables), query)

    @staticmethod
    @cache
    def _answer(tables: tuple[TableData, ...], query: str) -> ExecutionResult:
        answer = duckdb_runner._run(
            {
                "tables": [
                    {
                        "name": table.name,
                        "columns": [(column.name, column.sql_type) for column in table.columns],
                        "rows": [list(row) for row in table.rows],
                    }
                    for table in tables
                ],
                "query": query,
                "max_rows": 1000,
                "max_output_bytes": 1_000_000,
                "memory_mb": 256,
                "cpu_seconds": 10,
            }
        )
        rows = answer.get("rows")
        if not isinstance(rows, list):
            raise ExecutionFailed(ExecutionFailure(str(answer["reason"])), str(answer["message"]))
        return ExecutionResult(rows=tuple(tuple(row) for row in rows), truncated=answer["truncated"] is True)


def filled(seed: int) -> GeneratedChallenge:
    return fill_challenge(CATALOG, Track.DATA_ENGINEER, seed)


def sql_content(part: ChallengePart) -> SqlPartContent:
    assert isinstance(part.content, SqlPartContent)
    return part.content


def grade(part: ChallengePart, code: str) -> PartTestResults:
    return asyncio.run(run_sql_part_tests(InProcessSql(), part, code))


def solved(results: PartTestResults) -> bool:
    passed = results.hidden_total - results.hidden_failed
    return is_solved(PartResult(hidden_passed=passed, hidden_total=results.hidden_total))


def naming_tables(part: ChallengePart, query: str) -> str:
    """`query` with {0}, {1}... replaced by the part's tables, in the order the candidate sees them."""
    return query.format(*(table.name for table in sql_content(part).visible_tables))


# --- Every seed gives a fair challenge ------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_the_expected_solution_passes_and_the_starter_does_not_solve_the_part(seed: int) -> None:
    for part in filled(seed).parts:
        assert grade(part, part.expected_solution).passed
        starter = grade(part, part.starter_code)
        assert starter.visible_error is None  # it runs: the candidate fixes its logic, not its syntax
        assert not starter.visible_pass
        assert starter.hidden_failed * 2 >= starter.hidden_total


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_a_filled_part_has_the_shape_asked_of_an_ai_written_one(seed: int) -> None:
    challenge = filled(seed)
    parts = []
    for part in challenge.parts:
        fields = asdict(part)
        content = fields.pop("content")
        fields.pop("answer_points")  # only a Blueprint has them
        parts.append({**fields, **content})

    DataEngineerChallengePayload.model_validate({"scenario": challenge.scenario, "parts": parts})


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_the_statement_names_every_table_and_leaves_no_gap(seed: int) -> None:
    challenge = filled(seed)
    for part in challenge.parts:
        for table in sql_content(part).visible_tables:
            assert table.name in part.statement
            assert table.name in part.starter_code
        texts = (part.statement, part.starter_code, part.expected_solution, challenge.scenario)
        assert not any(
            "$" in text for text in (*texts, *part.prepared_questions, *sum(part.answer_points, ()))
        )


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_no_hidden_dataset_repeats_the_visible_data_or_another_one(seed: int) -> None:
    for part in filled(seed).parts:
        content = sql_content(part)
        datasets = [content.visible_tables, *(hidden.tables for hidden in content.hidden_datasets)]
        assert len(set(datasets)) == len(datasets)
        assert len({hidden.edge_case for hidden in content.hidden_datasets}) == len(content.hidden_datasets)


def test_br002_two_assessments_in_a_row_get_different_names_and_data() -> None:
    challenges = [filled(seed) for seed in range(100)]

    assert len({c.scenario for c in challenges}) > 20
    for part in (0, 1):
        assert len({c.parts[part].content for c in challenges}) == 100
        assert len({sql_content(c.parts[part]).visible_tables[0].name for c in challenges}) > 10


# --- A common mistake never solves a part (BR-004, BR-007) ----------------------------------------------

PART_1_MISTAKES = {
    "ranks before dropping the invalid records": """
        SELECT customer_id, email, city, updated_at FROM (
          SELECT *, row_number() OVER (
            PARTITION BY customer_id ORDER BY updated_at DESC NULLS LAST, record_id DESC) AS n
          FROM {0}) WHERE n = 1 AND trim(email) <> ''""",
    "keeps every record tied on the newest date": """
        SELECT customer_id, email, city, updated_at FROM {0} WHERE trim(email) <> ''
        QUALIFY rank() OVER (PARTITION BY customer_id ORDER BY updated_at DESC NULLS LAST) = 1""",
    "breaks a tie with the smallest id": """
        SELECT customer_id, email, city, updated_at FROM {0} WHERE trim(email) <> ''
        QUALIFY row_number() OVER (
          PARTITION BY customer_id ORDER BY updated_at DESC NULLS LAST, record_id) = 1""",
    "takes a blank e-mail as valid": """
        SELECT customer_id, email, city, updated_at FROM {0} WHERE email IS NOT NULL
        QUALIFY row_number() OVER (
          PARTITION BY customer_id ORDER BY updated_at DESC NULLS LAST, record_id DESC) = 1""",
    "puts a record with no date first": """
        SELECT customer_id, email, city, updated_at FROM {0} WHERE trim(email) <> ''
        QUALIFY row_number() OVER (
          PARTITION BY customer_id ORDER BY updated_at DESC NULLS FIRST, record_id DESC) = 1""",
    "takes the highest id as the newest": """
        SELECT customer_id, email, city, updated_at FROM {0} WHERE trim(email) <> ''
        QUALIFY row_number() OVER (PARTITION BY customer_id ORDER BY record_id DESC) = 1""",
    "mixes values of different records": """
        SELECT customer_id, max(email), max(city), max(updated_at) FROM {0}
        WHERE trim(email) <> '' GROUP BY customer_id""",
}

_REVENUE = """
    WITH items AS (
      SELECT order_id, {item_sum} AS gross FROM {{1}} GROUP BY order_id
    ), refunds AS (
      SELECT order_id, {refund_sum} AS refunded FROM {{2}} GROUP BY order_id
    )
    SELECT {month} AS month, count(*), {gross}, {refunded}, {gross} - {refunded}
    FROM {{0}} AS o {join} JOIN items USING (order_id) {refund_join} JOIN refunds USING (order_id)
    WHERE {where} GROUP BY {group} ORDER BY 1"""


def _revenue(**change: str) -> str:
    right = {
        "item_sum": "sum(quantity * unit_price)",
        "refund_sum": "sum(amount)",
        "month": "strftime(o.ordered_at, '%Y-%m')",
        "group": "1",
        "gross": "coalesce(sum(gross), 0)",
        "refunded": "coalesce(sum(refunded), 0)",
        "join": "LEFT",
        "refund_join": "LEFT",
        "where": "o.status = 'paid'",
    }
    return _REVENUE.format(**{**right, **change})


_JOINED = """
    SELECT strftime(o.ordered_at, '%Y-%m') AS month, count(DISTINCT o.order_id),
      coalesce(sum({distinct} i.quantity * i.unit_price), 0), coalesce(sum({distinct} r.amount), 0),
      coalesce(sum({distinct} i.quantity * i.unit_price), 0) - coalesce(sum({distinct} r.amount), 0)
    FROM {{0}} AS o LEFT JOIN {{1}} AS i USING (order_id) LEFT JOIN {{2}} AS r USING (order_id)
    WHERE o.status = 'paid' GROUP BY 1 ORDER BY 1"""

PART_2_MISTAKES = {
    "counts an item once per refund": _JOINED.format(distinct=""),
    "drops equal amounts with DISTINCT": _JOINED.format(distinct="DISTINCT"),
    "loses the orders with no refund": _revenue(refund_join="INNER"),
    "loses the orders with no items": _revenue(join="INNER"),
    "counts orders that were not paid": _revenue(where="true"),
    "gives NULL for a month with no refund": _revenue(refunded="sum(refunded)"),
    "ignores the quantity": _revenue(item_sum="sum(unit_price)"),
    "adds months of different years": _revenue(
        month="min(strftime(o.ordered_at, '%Y-%m'))", group="month(o.ordered_at)"
    ),
    "puts the refund in the month it was made": """
        WITH gross AS (
          SELECT strftime(o.ordered_at, '%Y-%m') AS month, count(DISTINCT o.order_id) AS orders,
            coalesce(sum(i.quantity * i.unit_price), 0) AS gross
          FROM {0} AS o LEFT JOIN {1} AS i USING (order_id) WHERE o.status = 'paid' GROUP BY 1
        ), refunds AS (
          SELECT strftime(r.refunded_at, '%Y-%m') AS month, sum(r.amount) AS refunded
          FROM {2} AS r JOIN {0} AS o USING (order_id) WHERE o.status = 'paid' GROUP BY 1
        )
        SELECT month, orders, gross, coalesce(refunded, 0), gross - coalesce(refunded, 0)
        FROM gross LEFT JOIN refunds USING (month) ORDER BY month""",
}


@pytest.mark.parametrize(
    ("number", "query"),
    [
        *(pytest.param(0, query, id=f"part 1 {name}") for name, query in PART_1_MISTAKES.items()),
        *(pytest.param(1, query, id=f"part 2 {name}") for name, query in PART_2_MISTAKES.items()),
    ],
)
def test_br007_a_common_mistake_does_not_solve_the_part(number: int, query: str) -> None:
    for seed in MISTAKE_SEEDS:
        part = filled(seed).parts[number]
        results = grade(part, naming_tables(part, query))
        assert results.visible_error is None
        assert not solved(results), f"seed {seed}"


@pytest.mark.parametrize(
    ("number", "query"),
    [
        (
            0,
            """SELECT r.customer_id, r.email, r.city, r.updated_at FROM {0} AS r
            WHERE trim(r.email) <> '' AND NOT EXISTS (
              SELECT 1 FROM {0} AS n WHERE n.customer_id = r.customer_id AND trim(n.email) <> '' AND (
                coalesce(n.updated_at, TIMESTAMP '0001-01-01'), n.record_id
              ) > (coalesce(r.updated_at, TIMESTAMP '0001-01-01'), r.record_id))""",
        ),
        (1, _revenue()),
    ],
)
def test_br004_another_right_query_passes(number: int, query: str) -> None:
    for seed in MISTAKE_SEEDS:
        part = filled(seed).parts[number]
        assert grade(part, naming_tables(part, query)).passed, f"seed {seed}"


# --- As the app runs it ---------------------------------------------------------------------------------


@pytest.mark.parametrize("part", [0, 1])
def test_br003_the_queries_run_within_the_limits_of_the_child_process(part: int) -> None:
    """The tests above run in this process: only here do the operating-system limits (Linux) apply."""
    sql = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=1000, max_concurrent=2)
    challenge_part = filled(1).parts[part]
    content = sql_content(challenge_part)

    async def failures() -> list[str]:
        found = []
        for name, tables in (
            ("visible", content.visible_tables),
            *((hidden.edge_case, hidden.tables) for hidden in content.hidden_datasets),
        ):
            for code in (challenge_part.expected_solution, challenge_part.starter_code):
                try:
                    await sql.run(tables, code)
                except ExecutionFailed as error:
                    found.append(f"{name}: {error.reason}: {error}")
        return found

    assert asyncio.run(failures()) == []


def test_br002_with_no_ai_the_app_gives_a_data_engineer_challenge() -> None:
    sql = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=1000, max_concurrent=2)

    challenge = asyncio.run(
        with_blueprints(make_settings(), None, sql, None).generate_challenge(Track.DATA_ENGINEER)
    )

    assert challenge == filled(challenge.seed)  # given only after `verify_challenge` ran on the real executor
