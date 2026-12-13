"""The whole challenge of a track generated in one AI call, validated before use (BR-007).

The answer holds the answer key (expected solutions, hidden datasets and tests, prepared questions), which
never leaves the server and is never logged (BR-002). Pydantic is the authority on the shape: Gemini also
gets `RESPONSE_SCHEMAS`, Groq only JSON mode and the shape spelled out in the system prompt (ADR 0001).
"""

import random
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, ClassVar, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    HiddenDataset,
    PythonPartContent,
    SourceFile,
    SqlPartContent,
    TableColumn,
    TableData,
    TypeScriptPartContent,
)
from src.application.ports.ai import ModelsFor
from src.application.services.ai_output import validated_any
from src.domain.policies.challenge_shape import (
    MIN_HIDDEN_CHECKS_PER_PART,
    PARTS_PER_TRACK,
    PREPARED_QUESTIONS_PER_PART,
    PYTHON_SOLUTION_MODULE,
    SQL_COLUMN_TYPES,
    TYPESCRIPT_SOLUTION_MODULE,
)
from src.domain.value_objects.track import Track

TEMPERATURE = 0.7

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _known_sql_type(value: str) -> str:
    if value not in SQL_COLUMN_TYPES:
        raise ValueError(f"sql_type must be one of {', '.join(SQL_COLUMN_TYPES)}")
    return value


def _unique(names: list[str], what: str) -> None:
    """Refuse a repeated name, case-insensitively: DuckDB identifiers and many file systems ignore case."""
    folded = [name.casefold() for name in names]
    if len(set(folded)) != len(folded):
        raise ValueError(f"{what} must be unique")


def _check_part_count(parts: int, track: Track) -> None:
    if parts != PARTS_PER_TRACK[track]:
        raise ValueError(f"{track.value} needs exactly {PARTS_PER_TRACK[track]} parts")


class _Payload(BaseModel):
    """Every field is required and no other key is accepted: a wrong answer is discarded, never filled in."""

    model_config = ConfigDict(extra="forbid")


class ColumnPayload(_Payload):
    name: Text
    sql_type: Annotated[Text, AfterValidator(_known_sql_type)]


class TablePayload(_Payload):
    name: Text
    columns: list[ColumnPayload] = Field(min_length=1)
    # Data, not text to tidy: an empty or padded string is a legitimate edge case, so cells are not stripped.
    rows: list[list[str | None]]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _unique([column.name for column in self.columns], "column names")
        width = len(self.columns)
        if any(len(row) != width for row in self.rows):
            raise ValueError(f"every row of {self.name} needs {width} cells")
        return self


class HiddenDatasetPayload(_Payload):
    edge_case: Text
    tables: list[TablePayload] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_tables(self) -> Self:
        _unique([table.name for table in self.tables], "table names")
        return self


type PreparedQuestions = Annotated[
    list[Text], Field(min_length=PREPARED_QUESTIONS_PER_PART, max_length=PREPARED_QUESTIONS_PER_PART)
]


class SqlPartPayload(_Payload):
    statement: Text
    starter_code: Text
    expected_solution: Text
    prepared_questions: PreparedQuestions
    row_order_matters: bool
    visible_tables: list[TablePayload] = Field(min_length=1)
    hidden_datasets: list[HiddenDatasetPayload] = Field(min_length=MIN_HIDDEN_CHECKS_PER_PART)

    @model_validator(mode="after")
    def _hidden_within_visible(self) -> Self:
        visible = [table.name for table in self.visible_tables]
        _unique(visible, "visible table names")
        for dataset in self.hidden_datasets:
            if not {table.name for table in dataset.tables} <= set(visible):
                raise ValueError("a hidden dataset may only hold tables the part shows")
        return self


class SourceFilePayload(_Payload):
    path: Text
    content: Text


class _CodePartPayload(_Payload):
    solution_module: ClassVar[str]
    statement: Text
    starter_code: Text
    expected_solution: Text
    prepared_questions: PreparedQuestions
    files: list[SourceFilePayload]
    visible_tests: list[SourceFilePayload] = Field(min_length=1)
    hidden_tests: list[SourceFilePayload] = Field(min_length=MIN_HIDDEN_CHECKS_PER_PART)

    @model_validator(mode="after")
    def _unique_paths(self) -> Self:
        every = [*self.files, *self.visible_tests, *self.hidden_tests]
        _unique([self.solution_module, *(source.path for source in every)], "file paths")
        return self


class TsPartPayload(_CodePartPayload):
    solution_module = TYPESCRIPT_SOLUTION_MODULE


class PyPartPayload(_CodePartPayload):
    solution_module = PYTHON_SOLUTION_MODULE


class DataEngineerChallengePayload(_Payload):
    scenario: Text
    parts: list[SqlPartPayload]

    @model_validator(mode="after")
    def _part_count(self) -> Self:
        _check_part_count(len(self.parts), Track.DATA_ENGINEER)
        return self


class FullStackChallengePayload(_Payload):
    scenario: Text
    parts: list[TsPartPayload]

    @model_validator(mode="after")
    def _part_count(self) -> Self:
        _check_part_count(len(self.parts), Track.FULL_STACK_ENGINEER)
        return self


class AiEngineerChallengePayload(_Payload):
    scenario: Text
    parts: list[PyPartPayload]

    @model_validator(mode="after")
    def _part_count(self) -> Self:
        _check_part_count(len(self.parts), Track.AI_ENGINEER)
        return self


# Gemini's `responseSchema` (its OpenAPI subset), mirroring the payloads above field by field.


def _object(properties: dict[str, object]) -> dict[str, object]:
    return {"type": "OBJECT", "properties": properties, "required": list(properties)}


def _array(
    items: dict[str, object], min_items: int | None = None, max_items: int | None = None
) -> dict[str, object]:
    schema: dict[str, object] = {"type": "ARRAY", "items": items}
    if min_items is not None:
        schema["minItems"] = min_items
    if max_items is not None:
        schema["maxItems"] = max_items
    return schema


_TEXT: dict[str, object] = {"type": "STRING"}
_TABLE = _object(
    {
        "name": _TEXT,
        "columns": _array(
            _object({"name": _TEXT, "sql_type": {"type": "STRING", "enum": list(SQL_COLUMN_TYPES)}}), 1
        ),
        "rows": _array(_array({"type": "STRING", "nullable": True})),
    }
)
_SOURCE_FILE = _object({"path": _TEXT, "content": _TEXT})
_QUESTIONS = _array(_TEXT, PREPARED_QUESTIONS_PER_PART, PREPARED_QUESTIONS_PER_PART)
_PART_TEXT: dict[str, object] = {
    "statement": _TEXT,
    "starter_code": _TEXT,
    "expected_solution": _TEXT,
    "prepared_questions": _QUESTIONS,
}
_CODE_PART = _object(
    {
        **_PART_TEXT,
        "files": _array(_SOURCE_FILE),
        "visible_tests": _array(_SOURCE_FILE, 1),
        "hidden_tests": _array(_SOURCE_FILE, MIN_HIDDEN_CHECKS_PER_PART),
    }
)


def _challenge_schema(track: Track, part: dict[str, object]) -> dict[str, object]:
    """A plain dict, not a read-only view: the HTTP client serializes it with `json`, which refuses one."""
    parts = PARTS_PER_TRACK[track]
    return _object({"scenario": _TEXT, "parts": _array(part, parts, parts)})


RESPONSE_SCHEMAS: Mapping[Track, Mapping[str, object]] = MappingProxyType(
    {
        Track.DATA_ENGINEER: _challenge_schema(
            Track.DATA_ENGINEER,
            _object(
                {
                    **_PART_TEXT,
                    "row_order_matters": {"type": "BOOLEAN"},
                    "visible_tables": _array(_TABLE, 1),
                    "hidden_datasets": _array(
                        _object({"edge_case": _TEXT, "tables": _array(_TABLE, 1)}), MIN_HIDDEN_CHECKS_PER_PART
                    ),
                }
            ),
        ),
        Track.FULL_STACK_ENGINEER: _challenge_schema(Track.FULL_STACK_ENGINEER, _CODE_PART),
        Track.AI_ENGINEER: _challenge_schema(Track.AI_ENGINEER, _CODE_PART),
    }
)

# The system prompts. Groq gets no schema, so each spells out the whole shape; no candidate content goes here.

_RULES = """You write a rigorous technical challenge that certifies a candidate's skill.
The scenario is one realistic business situation split into {parts} parts, solved in order, each harder than
the one before. Each part has:
- "statement": what the candidate must do in this part, precise enough to have one correct behaviour.
- "starter_code": the code the candidate starts editing. It must fail at least half of the hidden checks.
- "expected_solution": a correct solution. It must pass every visible and hidden check.
- "prepared_questions": exactly {questions} questions asked in an interview after the test. Each asks the
  candidate to justify a decision they had to make in this part (a trade-off, an edge case, a design
  choice); never one answered by restating the statement.
Write "scenario", "statement" and "prepared_questions" in Brazilian Portuguese, with correct accents, and
also every code comment, docstring and test failure message. Identifiers, file names, table names and column
names are in English; the statement quotes them as they are.
{track_rules}
Return strictly one JSON object in exactly this shape, with no other key, no markdown and no code fence.
Every string is non-empty unless stated otherwise.
{shape}"""

_DATA_ENGINEER_RULES = """Track: Data Engineer. Every query is DuckDB SQL: "starter_code" and
"expected_solution" are each one SELECT query over the part's tables.
- "row_order_matters": true only when "statement" asks for the rows in a given order; then it names every
  sort key, so that one order is correct, and "expected_solution" has that ORDER BY. Otherwise false.
- "visible_tables": the tables the candidate sees, with a few representative rows.
- "hidden_datasets": edge cases the visible rows do not show (nulls, duplicates, empty tables, boundary
  values). Each replaces the rows of the visible tables it names, with the same columns. A hidden dataset
  holds input data only, never the expected output: the answer comes from running "expected_solution".
- A cell is a string in its column type's DuckDB literal form (DATE as YYYY-MM-DD, TIMESTAMP as
  YYYY-MM-DD HH:MM:SS, BOOLEAN as true or false), or null for SQL NULL. Every row has one cell per column.
- "sql_type" is one of: {sql_types}."""

_DATA_ENGINEER_SHAPE = """{{
  "scenario": string,
  "parts": [  // exactly {parts} items
    {{
      "statement": string,
      "starter_code": string,
      "expected_solution": string,
      "prepared_questions": [string],  // exactly {questions} items
      "row_order_matters": true or false,
      "visible_tables": [table],  // at least 1, unique names
      "hidden_datasets": [  // at least {hidden}, each a different edge case
        {{"edge_case": string, "tables": [table]}}  // at least 1 table, each one named in visible_tables
      ]
    }}
  ]
}}
where table is
{{
  "name": string,
  "columns": [{{"name": string, "sql_type": string}}],  // at least 1, unique names
  "rows": [[string or null]]  // may be empty; a cell may be an empty string
}}"""

_AI_ENGINEER_RULES = """Track: AI Engineer. Code is Python 3.12 with the standard library and Pydantic 2 only;
tests are pytest. The scenario builds a feature on top of a language model. Part 1 turns the model's raw text
into validated structured data; part 2 answers from given documents (retrieval, then an answer that cites its
sources). The code never calls a real model or the network: where it needs one, it receives the model as a
function from prompt to text, and the tests pass a fake one with fixed answers.
- "starter_code" and "expected_solution" are each the whole content of the module "{module}", the only file
  the candidate edits. Tests and files import it as in from solution import x.
- "files": read-only Python files beside it (types, documents, helpers); may be empty.
- "visible_tests": pytest files the candidate sees and runs.
- "hidden_tests": pytest files the candidate never sees, covering edge cases the visible tests leave out
  (malformed or truncated JSON, a missing or wrongly typed field, an invented source, no relevant document,
  instructions hidden in a document).
- Every "path" is a file name with no folder, unique within the part and never "{module}"; a test file is
  named test_<case>.py. Every test is deterministic: no clock, no randomness."""

_FULL_STACK_RULES = """Track: Full Stack Engineer. Code is TypeScript with no package and no DOM; tests are
Vitest.
- "starter_code" and "expected_solution" are each the whole content of the module "{module}", the only file
  the candidate edits. Tests and files import it with a relative path, as in import {{ x }} from "./solution".
- "files": read-only TypeScript files beside it (types, fixtures, helpers); may be empty.
- "visible_tests": Vitest files the candidate sees and runs.
- "hidden_tests": Vitest files the candidate never sees, covering edge cases the visible tests leave out
  (empty input, duplicates, boundaries, invalid values).
- Every "path" is relative to the project root, uses only letters, digits, dots, hyphens, underscores and
  slashes, is unique within the part and never "{module}"; a test file is named <case>.test.ts. Every test is
  deterministic: no clock, no randomness, no network."""

_CODE_SHAPE = """{{
  "scenario": string,
  "parts": [  // exactly {parts} items
    {{
      "statement": string,
      "starter_code": string,
      "expected_solution": string,
      "prepared_questions": [string],  // exactly {questions} items
      "files": [file],  // may be empty
      "visible_tests": [file],  // at least 1
      "hidden_tests": [file]  // at least {hidden}, each a different edge case
    }}
  ]
}}
where file is {{"path": string, "content": string}}"""


def _system_prompt(track: Track, track_rules: str, shape: str) -> str:
    counts = {
        "parts": PARTS_PER_TRACK[track],
        "questions": PREPARED_QUESTIONS_PER_PART,
        "hidden": MIN_HIDDEN_CHECKS_PER_PART,
    }
    return _RULES.format(**counts, track_rules=track_rules, shape=shape.format(**counts))


SYSTEM_PROMPTS: Mapping[Track, str] = MappingProxyType(
    {
        Track.DATA_ENGINEER: _system_prompt(
            Track.DATA_ENGINEER,
            _DATA_ENGINEER_RULES.format(sql_types=", ".join(SQL_COLUMN_TYPES)),
            _DATA_ENGINEER_SHAPE,
        ),
        Track.FULL_STACK_ENGINEER: _system_prompt(
            Track.FULL_STACK_ENGINEER,
            _FULL_STACK_RULES.format(module=TYPESCRIPT_SOLUTION_MODULE),
            _CODE_SHAPE,
        ),
        Track.AI_ENGINEER: _system_prompt(
            Track.AI_ENGINEER, _AI_ENGINEER_RULES.format(module=PYTHON_SOLUTION_MODULE), _CODE_SHAPE
        ),
    }
)


def _user_prompt(track: Track, seed: int) -> str:
    return f"Generate the challenge for the track '{track.value}'. Use seed {seed} to vary the scenario."


def _table(table: TablePayload) -> TableData:
    return TableData(
        name=table.name,
        columns=tuple(TableColumn(name=column.name, sql_type=column.sql_type) for column in table.columns),
        rows=tuple(tuple(row) for row in table.rows),
    )


def _source(source: SourceFilePayload) -> SourceFile:
    return SourceFile(path=source.path, content=source.content)


def _data_engineer_challenge(payload: DataEngineerChallengePayload, seed: int) -> GeneratedChallenge:
    return GeneratedChallenge(
        track=Track.DATA_ENGINEER,
        seed=seed,
        scenario=payload.scenario,
        parts=tuple(
            ChallengePart(
                statement=part.statement,
                starter_code=part.starter_code,
                expected_solution=part.expected_solution,
                prepared_questions=tuple(part.prepared_questions),
                content=SqlPartContent(
                    visible_tables=tuple(_table(table) for table in part.visible_tables),
                    hidden_datasets=tuple(
                        HiddenDataset(
                            edge_case=dataset.edge_case,
                            tables=tuple(_table(table) for table in dataset.tables),
                        )
                        for dataset in part.hidden_datasets
                    ),
                    row_order_matters=part.row_order_matters,
                ),
            )
            for part in payload.parts
        ),
    )


def _code_challenge(
    track: Track,
    payload: FullStackChallengePayload | AiEngineerChallengePayload,
    content: type[TypeScriptPartContent | PythonPartContent],
    seed: int,
) -> GeneratedChallenge:
    return GeneratedChallenge(
        track=track,
        seed=seed,
        scenario=payload.scenario,
        parts=tuple(
            ChallengePart(
                statement=part.statement,
                starter_code=part.starter_code,
                expected_solution=part.expected_solution,
                prepared_questions=tuple(part.prepared_questions),
                content=content(
                    files=tuple(_source(source) for source in part.files),
                    visible_tests=tuple(_source(source) for source in part.visible_tests),
                    hidden_tests=tuple(_source(source) for source in part.hidden_tests),
                ),
            )
            for part in payload.parts
        ),
    )


class GeminiChallengeService:
    def __init__(self, models_for_track: Mapping[Track, ModelsFor]) -> None:
        """`models_for_track` gives, per track, the guarded providers in fallback order (ADR 0001).

        `main.py` builds one `ModelsFor` per track, Gemini's answering in `RESPONSE_SCHEMAS[track]`; the
        circuit and the budget are per provider, shared by every track. It must cover exactly the tracks that
        generate a challenge: a wiring mistake fails at boot, not on a candidate's request.
        """
        if set(models_for_track) != set(PARTS_PER_TRACK):
            raise ValueError("models_for_track must cover exactly the tracks that generate a challenge")
        self._models_for_track: Mapping[Track, ModelsFor] = MappingProxyType(dict(models_for_track))

    async def generate_challenge(self, track: Track, assessment_id: str | None = None) -> GeneratedChallenge:
        seed = random.randint(10000, 99999)  # noqa: S311
        user = _user_prompt(track, seed)
        models = self._models_for_track[track](assessment_id)
        match track:
            case Track.DATA_ENGINEER:
                sql = await validated_any(models, SYSTEM_PROMPTS[track], user, DataEngineerChallengePayload)
                return _data_engineer_challenge(sql, seed)
            case Track.FULL_STACK_ENGINEER:
                ts = await validated_any(models, SYSTEM_PROMPTS[track], user, FullStackChallengePayload)
                return _code_challenge(track, ts, TypeScriptPartContent, seed)
            case Track.AI_ENGINEER:
                py = await validated_any(models, SYSTEM_PROMPTS[track], user, AiEngineerChallengePayload)
                return _code_challenge(track, py, PythonPartContent, seed)
