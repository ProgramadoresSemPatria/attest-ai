"""A generated challenge on real DuckDB SQL, and the model answers that drive one assessment end to end.

The challenge is what a model would return in `gemini_challenge.RESPONSE_SCHEMA`; the questions, grading and
feedback quote `CORRECT_SOLUTION`, so they are grounded in the code the candidate submits.
"""

import json

DATASET_SQL = (
    "CREATE TABLE shop_orders (id INTEGER, customer_id INTEGER, amount DECIMAL(10, 2), status VARCHAR);\n"
    "INSERT INTO shop_orders VALUES (1, 1, 10.00, 'paid'), (2, 1, 5.00, 'refunded'), (3, 2, 7.50, 'paid');"
)
HIDDEN_CASE = (
    "CREATE TABLE shop_orders (id INTEGER, customer_id INTEGER, amount DECIMAL(10, 2), status VARCHAR);\n"
    "INSERT INTO shop_orders VALUES (1, 3, NULL, 'paid'), (2, 3, 4.00, 'paid'), (3, 4, 9.00, 'refunded');"
)
EXPECTED_SOLUTION = (
    "SELECT customer_id, SUM(amount) AS paid_total FROM shop_orders\n"
    "WHERE status = 'paid' GROUP BY customer_id"
)
STATEMENT = "For each customer, report the total amount of their paid orders: customer_id and paid_total."

CHALLENGE_OUTPUT: dict[str, object] = {
    "statement": STATEMENT,
    "dataset_sql": DATASET_SQL,
    "expected_solution": EXPECTED_SOLUTION,
    "hidden_cases": [HIDDEN_CASE],
}

# Another alias and another order: the comparison ignores both.
CORRECT_SOLUTION = (
    "SELECT customer_id, sum(amount) AS total\n"
    "FROM shop_orders\n"
    "WHERE status = 'paid' -- keeps refunds out\n"
    "GROUP BY customer_id ORDER BY customer_id DESC"
)
# Counts refunds: right on no dataset.
WRONG_SOLUTION = "SELECT customer_id, sum(amount) AS total\nFROM shop_orders\nGROUP BY customer_id"


def question(text: str, line: int, snippet: str) -> dict[str, object]:
    return {"question": {"text": text, "line_start": line, "line_end": line, "snippet": snippet}}


FIRST_QUESTION = question("Why do you filter on status before grouping here?", 3, "status = 'paid'")
SECOND_QUESTION = question(
    "What would sum(amount) give if every amount of a customer were NULL?", 1, "sum(amount)"
)
THIRD_QUESTION = question("Why GROUP BY customer_id and not by the order id?", 4, "GROUP BY customer_id")
NO_QUESTION: dict[str, object] = {"question": None}

ANSWERS = (
    "Refunded orders are not revenue, so the WHERE keeps refunds out before the sum.",
    "SUM ignores NULLs, so a customer whose amounts are all NULL gets NULL, not zero.",
    "One row per customer is the grain the statement asks for.",
)


def grading(score: int = 70, quote: str = "keeps refunds out") -> dict[str, object]:
    judgement = {"score": score, "evidence": [quote]}
    return {"technical": judgement, "reasoning": judgement, "independence": judgement}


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
