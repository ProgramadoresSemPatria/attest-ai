"""Challenge generation (BR-002, ADR 0001): a new SQL challenge and its answer key, validated.

The model writes, in one strict output, the statement, the DuckDB SQL that creates the visible tables and
rows, the expected solution and 1 to 5 hidden cases (the same tables with other rows). The seed is the
server's, kept with the assessment. Output outside the schema, or with a hidden case equal to the visible
dataset, is discarded and requested again within the same AI operation (BR-007); the use case then runs the
expected solution in the isolated executor before anything is stored. Only the Data Engineer track reaches
here: the others stay off until the D-01 sandbox (BR-003).
"""

import random
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.application.dto.challenge import GeneratedChallenge
from src.application.ports.ai import AiOutputRejected, ModelsFor
from src.application.services.ai_output import validated_any
from src.domain.value_objects.track import Track

# Sizes (ADR 0002: the dataset size needs a limit, since every execution loads it).
STATEMENT_MAX_CHARS = 4000
SQL_MAX_CHARS = 20000
HIDDEN_CASES_MAX = 5

_Text = Annotated[str, StringConstraints(min_length=1, max_length=STATEMENT_MAX_CHARS, pattern=r"\S")]
_Sql = Annotated[str, StringConstraints(min_length=1, max_length=SQL_MAX_CHARS, pattern=r"\S")]


class GeneratedChallengePayload(BaseModel):
    """The model's answer. Every field is required and exact: a missing or extra one is discarded (BR-007)."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    statement: _Text
    dataset_sql: _Sql
    expected_solution: _Sql
    hidden_cases: Annotated[tuple[_Sql, ...], Field(min_length=1, max_length=HIDDEN_CASES_MAX)]


RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "statement": {"type": "STRING"},
        "dataset_sql": {"type": "STRING"},
        "expected_solution": {"type": "STRING"},
        "hidden_cases": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "minItems": 1,
            "maxItems": HIDDEN_CASES_MAX,
        },
    },
    "required": ["statement", "dataset_sql", "expected_solution", "hidden_cases"],
}
TEMPERATURE = 0.7

# Prose for the model, not a query: S608 matches its SQL keywords.
SYSTEM = f"""You write SQL challenges for the Data Engineer track of attest.ai, run on DuckDB.

Return one JSON object with exactly these fields:
- "statement": the business problem in plain prose, the tables to use and the exact output columns expected. \
Never write the solution, a query or a hint of the query in it.
- "dataset_sql": DuckDB SQL that creates the tables (CREATE TABLE) and fills them (INSERT), with table and \
column names specific to this scenario, and no more than 60 rows in all.
- "expected_solution": one SELECT query that solves the statement on these tables.
- "hidden_cases": 1 to {HIDDEN_CASES_MAX} more scripts, each creating the same tables with the same columns \
and other rows that test edge cases (NULLs, ties, duplicates, empty groups). Each must differ from \
dataset_sql.

Use only CREATE TABLE and INSERT in the scripts, never files, URLs, extensions or settings. \
Return strictly JSON."""  # noqa: S608


class GeminiChallengeService:
    def __init__(self, models_for: ModelsFor) -> None:
        """`models_for` gives the guarded providers in fallback order; Gemini's answers in `RESPONSE_SCHEMA`.

        The prompt and the output schema are the same for every provider (ADR 0001).
        """
        self._models_for = models_for

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        seed = random.randint(10000, 99999)  # noqa: S311 (variety between challenges, not a secret)
        prompt = (
            f"Write a new challenge for the track '{track.value}'. Seed: {seed}. Derive the scenario, the "
            "table names and the data from the seed, so another seed gives another challenge."
        )
        checked = await validated_any(
            self._models_for(assessment_id), SYSTEM, prompt, GeneratedChallengePayload, check=_check
        )
        return GeneratedChallenge(
            seed=seed,
            statement=checked.statement,
            dataset_sql=checked.dataset_sql,
            expected_solution=checked.expected_solution,
            hidden_cases=checked.hidden_cases,
        )


def _check(payload: GeneratedChallengePayload) -> None:
    visible = payload.dataset_sql.strip()
    if any(case.strip() == visible for case in payload.hidden_cases):
        raise AiOutputRejected("challenge_hidden_case_repeats_dataset")
