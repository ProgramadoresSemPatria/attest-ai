"""A generated challenge on real DuckDB SQL, and the model answers that drive one assessment end to end.

The challenge is what a model would return in `gemini_challenge.RESPONSE_SCHEMAS`, two Data Engineer parts;
the questions, grading and feedback quote `CORRECT_SOLUTION`, so they are grounded in the submitted code.
"""

import json

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    HiddenDataset,
    SqlPartContent,
    TableColumn,
    TableData,
)
from src.domain.value_objects.track import Track

COLUMNS = (
    TableColumn(name="id", sql_type="INTEGER"),
    TableColumn(name="customer_id", sql_type="INTEGER"),
    TableColumn(name="amount", sql_type="DECIMAL(18,2)"),
    TableColumn(name="status", sql_type="VARCHAR"),
)
VISIBLE = TableData(
    name="shop_orders",
    columns=COLUMNS,
    rows=(("1", "1", "10.00", "paid"), ("2", "1", "5.00", "refunded"), ("3", "2", "7.50", "paid")),
)
# Edge cases: a NULL amount, a customer with refunds only, equal totals, a single row, refunds only. Four at
# least: a part is solved from 3 of 4 hidden tests (BR-007, MIN_HIDDEN_CHECKS_PER_PART).
HIDDEN = TableData(
    name="shop_orders",
    columns=COLUMNS,
    rows=(("1", "3", None, "paid"), ("2", "3", "4.00", "paid"), ("3", "4", "9.00", "refunded")),
)
HIDDEN_CASES: tuple[tuple[str, TableData], ...] = (
    ("NULL amounts and refunds only", HIDDEN),
    (
        "two customers with equal totals",
        TableData(
            name="shop_orders",
            columns=COLUMNS,
            rows=(("1", "5", "3.00", "paid"), ("2", "6", "3.00", "paid"), ("3", "6", "1.00", "refunded")),
        ),
    ),
    (
        "a single paid order",
        TableData(name="shop_orders", columns=COLUMNS, rows=(("1", "7", "2.50", "paid"),)),
    ),
    (
        "refunds only",
        TableData(
            name="shop_orders",
            columns=COLUMNS,
            rows=(("1", "8", "6.00", "refunded"), ("2", "9", "1.00", "refunded")),
        ),
    ),
)
SCENARIO = "A shop reviews its paid orders per customer."
STATEMENT = "For each customer, report the total amount of their paid orders: customer_id and paid_total."
STATEMENT_2 = "For each customer, count their paid orders: customer_id and paid_orders."
EXPECTED_SOLUTION = (
    "SELECT customer_id, SUM(amount) AS paid_total FROM shop_orders\n"
    "WHERE status = 'paid' GROUP BY customer_id"
)
EXPECTED_SOLUTION_2 = (
    "SELECT customer_id, COUNT(*) AS paid_orders FROM shop_orders\nWHERE status = 'paid' GROUP BY customer_id"
)
# Counts refunds: right on no visible dataset, so each starter fails its part's tests.
WRONG_SOLUTION = "SELECT customer_id, sum(amount) AS total\nFROM shop_orders\nGROUP BY customer_id"
WRONG_SOLUTION_2 = "SELECT customer_id, count(*) AS n\nFROM shop_orders\nGROUP BY customer_id"
PREPARED = ("Why filter before grouping?", "What does a NULL amount do to the total?")


def _table_output(table: TableData) -> dict[str, object]:
    return {
        "name": table.name,
        "columns": [{"name": column.name, "sql_type": column.sql_type} for column in table.columns],
        "rows": [list(row) for row in table.rows],
    }


def _part_output(statement: str, starter: str, expected: str) -> dict[str, object]:
    return {
        "statement": statement,
        "starter_code": starter,
        "expected_solution": expected,
        "prepared_questions": list(PREPARED),
        "row_order_matters": False,
        "visible_tables": [_table_output(VISIBLE)],
        "hidden_datasets": [
            {"edge_case": edge_case, "tables": [_table_output(table)]} for edge_case, table in HIDDEN_CASES
        ],
    }


# What a model returns in `gemini_challenge.RESPONSE_SCHEMAS[Track.DATA_ENGINEER]`.
CHALLENGE_OUTPUT: dict[str, object] = {
    "scenario": SCENARIO,
    "parts": [
        _part_output(STATEMENT, WRONG_SOLUTION, EXPECTED_SOLUTION),
        _part_output(STATEMENT_2, WRONG_SOLUTION_2, EXPECTED_SOLUTION_2),
    ],
}


def sql_part(statement: str, starter: str, expected: str) -> ChallengePart:
    return ChallengePart(
        statement=statement,
        starter_code=starter,
        expected_solution=expected,
        prepared_questions=PREPARED,
        content=SqlPartContent(
            visible_tables=(VISIBLE,),
            hidden_datasets=tuple(
                HiddenDataset(edge_case=edge_case, tables=(table,)) for edge_case, table in HIDDEN_CASES
            ),
            row_order_matters=False,
        ),
    )


def challenge(seed: int = 12345) -> GeneratedChallenge:
    """`CHALLENGE_OUTPUT` as the generator returns it."""
    return GeneratedChallenge(
        track=Track.DATA_ENGINEER,
        seed=seed,
        scenario=SCENARIO,
        parts=(
            sql_part(STATEMENT, WRONG_SOLUTION, EXPECTED_SOLUTION),
            sql_part(STATEMENT_2, WRONG_SOLUTION_2, EXPECTED_SOLUTION_2),
        ),
    )


# Another alias and another order: the comparison ignores both.
CORRECT_SOLUTION = (
    "SELECT customer_id, sum(amount) AS total\n"
    "FROM shop_orders\n"
    "WHERE status = 'paid' -- keeps refunds out\n"
    "GROUP BY customer_id ORDER BY customer_id DESC"
)
CORRECT_SOLUTION_2 = "SELECT customer_id, count(*) AS n\nFROM shop_orders\nWHERE status = 'paid'\nGROUP BY 1"
# One query per part, as `POST /challenge/submit` takes them.
SOLUTIONS = [CORRECT_SOLUTION, CORRECT_SOLUTION_2]
WRONG_SOLUTIONS = [WRONG_SOLUTION, WRONG_SOLUTION_2]

# The submission as the AI reads it (`submitted_document`): line 1 is "=== Part 1 ===", CORRECT_SOLUTION is
# lines 2 to 5, "=== Part 2 ===" is line 6. The questions below cite those document lines.


def question(text: str, line: int, snippet: str) -> dict[str, object]:
    return {"question": {"text": text, "line_start": line, "line_end": line, "snippet": snippet}}


FIRST_QUESTION = question("Why do you filter on status before grouping here?", 4, "status = 'paid'")
SECOND_QUESTION = question(
    "What would sum(amount) give if every amount of a customer were NULL?", 2, "sum(amount)"
)
THIRD_QUESTION = question("Why GROUP BY customer_id and not by the order id?", 5, "GROUP BY customer_id")

ANSWERS = (
    "Refunded orders are not revenue, so the WHERE keeps refunds out before the sum.",
    "SUM ignores NULLs, so a customer whose amounts are all NULL gets NULL, not zero.",
    "One row per customer is the grain the statement asks for.",
)


def grading(score: int = 80, quote: str = "keeps refunds out") -> dict[str, object]:
    """The AI scores reasoning and Independence only; technical comes from the hidden tests (BR-007)."""
    judgement = {"score": score, "evidence": [quote]}
    return {"reasoning": judgement, "independence": judgement}


def feedback() -> dict[str, object]:
    point = {
        "text": "The filter on paid orders is placed before the aggregation.",
        "evidence": "keeps refunds out",
    }
    return {
        "strengths": [point],
        "mistakes": [{"text": "NULL amounts are not discussed in the code.", "evidence": "sum(amount)"}],
        "improvements": [
            {"text": "State the grain of the result in a comment.", "evidence": "GROUP BY customer_id"}
        ],
        "recommendations": ["Read about how aggregate functions treat NULL."],
    }


def as_text(output: dict[str, object]) -> str:
    return json.dumps(output)
