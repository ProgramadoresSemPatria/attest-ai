"""BR-002, BR-018: the AI Engineer Blueprints, filled from several seeds, their tests run here.

The sandbox (ADR 0011) is not used: only the team's own code runs, in this process for speed, and one seed
goes through the sandbox's own pytest driver.
"""

import asyncio
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from types import ModuleType

import pytest

from src.application.blueprints.catalog import CATALOG
from src.application.dto.challenge import (
    ChallengePart,
    GeneratedChallenge,
    PythonPartContent,
    SourceFile,
    TypeScriptPartContent,
)
from src.application.ports.execution import CodeResult
from src.application.services.blueprint_selection import fill_challenge
from src.application.services.part_tests import run_part_tests
from src.application.services.sql_part_tests import PartTestResults
from src.domain.entities.report import PartResult
from src.domain.policies.challenge_shape import PYTHON_SOLUTION_MODULE
from src.domain.policies.score import is_solved
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_challenge import AiEngineerChallengePayload
from src.infrastructure.execution import code_executor
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from src.main import with_blueprints
from tests.conftest import make_settings

SEEDS = range(30)
MISTAKE_SEEDS = range(5)
SQL = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=1000, max_concurrent=2)  # never called


class InProcessCode:
    """A `CodeExecutor` that calls each file's test functions: only the team's code comes here."""

    async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
        visible = [self._error(content, test, code) for test in content.visible_tests]
        hidden = [self._error(content, test, code) for test in content.hidden_tests]
        return CodeResult(
            visible=tuple(error is None for error in visible),
            hidden=tuple(error is None for error in hidden),
            visible_output="\n".join(error for error in visible if error),
        )

    @staticmethod
    def _error(content: PythonPartContent | TypeScriptPartContent, test: SourceFile, code: str) -> str | None:
        sources = (*content.files, SourceFile(PYTHON_SOLUTION_MODULE, code), test)
        names = [source.path.removesuffix(".py") for source in sources]
        try:
            for name, source in zip(names, sources, strict=True):
                module = ModuleType(name)
                sys.modules[name] = module
                # `dont_inherit`: the candidate's Python has no future import of this file.
                exec(compile(source.content, source.path, "exec", dont_inherit=True), module.__dict__)  # noqa: S102
            tests = [
                value for name, value in vars(sys.modules[names[-1]]).items() if name.startswith("test_")
            ]
            assert tests
            for run in tests:
                run()
        except (Exception, pytest.fail.Exception) as error:  # noqa: BLE001 (a failed test, whatever the reason)
            return f"{test.path}: {type(error).__name__}: {error}"
        finally:
            for name in names:
                sys.modules.pop(name, None)
        return None


def filled(seed: int) -> GeneratedChallenge:
    return fill_challenge(CATALOG, Track.AI_ENGINEER, seed)


def python_content(part: ChallengePart) -> PythonPartContent:
    assert isinstance(part.content, PythonPartContent)
    return part.content


def grade(part: ChallengePart, code: str) -> PartTestResults:
    return asyncio.run(run_part_tests(SQL, InProcessCode(), part, code))


def solved(results: PartTestResults) -> bool:
    passed = results.hidden_total - results.hidden_failed
    return is_solved(PartResult(hidden_passed=passed, hidden_total=results.hidden_total))


# --- Every seed gives a fair challenge ------------------------------------------------------------------


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_the_expected_solution_passes_and_the_starter_does_not_solve_the_part(seed: int) -> None:
    for part in filled(seed).parts:
        expected = grade(part, part.expected_solution)
        assert expected.passed, expected.visible_error
        starter = grade(part, part.starter_code)
        assert not starter.visible_pass
        assert starter.hidden_failed * 2 >= starter.hidden_total


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_a_filled_part_has_the_shape_asked_of_an_ai_written_one(seed: int) -> None:
    challenge = filled(seed)
    parts = []
    for part in challenge.parts:
        fields = asdict(part)
        content = fields.pop("content")
        content.pop("kind")
        fields.pop("answer_points")  # only a Blueprint has them
        parts.append({**fields, **content})

    AiEngineerChallengePayload.model_validate({"scenario": challenge.scenario, "parts": parts})


def _candidate_texts(part: ChallengePart) -> Iterator[str]:
    content = python_content(part)
    yield from (part.statement, part.starter_code)
    yield from (source.content for source in (*content.files, *content.visible_tests))


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_no_gap_is_left_unfilled_and_no_code_is_broken(seed: int) -> None:
    challenge = filled(seed)
    for part in challenge.parts:
        content = python_content(part)
        texts = (*_candidate_texts(part), part.expected_solution, *part.prepared_questions)
        assert not any("$" in text for text in (challenge.scenario, *texts, *sum(part.answer_points, ())))
        assert not any("$" in test.content for test in content.hidden_tests)
        sources = (*content.files, *content.visible_tests, *content.hidden_tests)
        for code in (part.starter_code, part.expected_solution, *(source.content for source in sources)):
            compile(code, "part", "exec", dont_inherit=True)


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_nothing_the_candidate_sees_carries_a_hidden_test(seed: int) -> None:
    for part in filled(seed).parts:
        content = python_content(part)
        hidden = [test.content for test in content.hidden_tests]
        assert len(set(hidden)) == len(hidden)
        shown = "\n".join(_candidate_texts(part))
        for test in content.hidden_tests:
            assert test.path not in shown
            for line in test.content.splitlines():
                if line.startswith("def test_"):
                    assert line not in shown


def test_br002_two_assessments_in_a_row_get_different_names_and_data() -> None:
    challenges = [filled(seed) for seed in range(100)]

    assert len({c.scenario for c in challenges}) > 5
    for part in (0, 1):
        assert len({c.parts[part].content for c in challenges}) == 100
        assert len({c.parts[part].starter_code for c in challenges}) >= 3


# --- A common mistake never solves a part (BR-004, BR-007) ----------------------------------------------

# Each one is the expected solution with one piece changed. {level}, {code} are the part's drawn names.
PART_1_MISTAKES = {
    "reads only a clean JSON": (
        "return decoder.raw_decode(text, start)[0]",
        "return json.loads(text)",
    ),
    "cuts from the first brace to the last one": (
        "return decoder.raw_decode(text, start)[0]",
        'return json.loads(text[text.find("{") : text.rfind("}") + 1])',
    ),
    "stops at the first closing brace": (
        "return decoder.raw_decode(text, start)[0]",
        'return json.loads(text[start : text.find("}", start) + 1])',
    ),
    "converts values of the wrong type": ("strict=True, ", ""),
    "accepts a number out of range": ("Field(ge=1, le=MAX_LEVEL)", "Field(ge=1)"),
    "refuses the highest number": ("le=MAX_LEVEL", "lt=MAX_LEVEL"),
    "takes any category": ("if known not in CATEGORIES:", "if not known:"),
    "refuses a category in capitals": ("known = value.lower()", "known = value"),
    "swaps an unknown category for the first one": (
        'raise ValueError("categoria fora da lista")',
        "return CATEGORIES[0]",
    ),
    "takes a summary of any length": (", max_length=MAX_SUMMARY)", ")"),
    "takes a blank summary": ("Field(min_length=1, max_length=MAX_SUMMARY)", "Field(max_length=MAX_SUMMARY)"),
    "measures the summary before trimming it": ("str_strip_whitespace=True", "str_strip_whitespace=False"),
    "takes an invented code": ("not in message", "is False"),
    "never asks again": ("range(MAX_CALLS)", "range(1)"),
    "asks once too many": ("range(MAX_CALLS)", "range(MAX_CALLS + 1)"),
    "asks again with the same prompt": ("prompt = _retry_prompt(message, raw)", "prompt = _prompt(message)"),
    "hides an error of the model itself": (
        "raw = model(prompt)\n",
        'try:\n            raw = model(prompt)\n        except Exception:\n            raw = ""\n',
    ),
    "lets its own error out at the end": (
        'raise InvalidModelOutput("nenhuma resposta válida")',
        'raise ValueError("nenhuma resposta válida")',
    ),
}

PART_2_MISTAKES = {
    "tells accents apart": ('unicodedata.normalize("NFKD", text.lower())', "text.lower()"),
    "tells capitals apart": ("text.lower()", "text"),
    "counts short words": ("if len(word) >= MIN_WORD_LENGTH", "if word"),
    "counts a piece of a word": (
        "len(wanted & _words(document.text))",
        "sum(word in _plain(document.text) for word in wanted)",
    ),
    "counts a repeated word again": (
        "len(wanted & _words(document.text))",
        "sum(_plain(document.text).count(word) for word in wanted)",
    ),
    "takes a document with one word in common": (">= MIN_COMMON_WORDS", ">= 1"),
    "sends every relevant document": ("[:MAX_DOCUMENTS]", ""),
    "keeps the last ones of a tie": (
        "sorted(relevant, key=score, reverse=True)",
        "sorted(relevant, key=score)[::-1]",
    ),
    "takes the first ones instead of the best": ("sorted(relevant, key=score, reverse=True)", "relevant"),
    "calls the model with no document": ("if not chosen:", "if False:"),
    "does not say how to refuse": ("{NO_ANSWER}", "nada"),
    "lets a document close its block": ('.replace("<", "&lt;")', ""),
    "takes an invented source": ("if not cited or not set(cited) <= sent:", "if not cited:"),
    "takes a source it did not send": (
        "sent = {document.doc_id for document in chosen}",
        "sent = {document.doc_id for document in documents}",
    ),
    "takes an answer with no source": (
        "if not cited or not set(cited) <= sent:",
        "if not set(cited) <= sent:",
    ),
    "takes an answer when one of the sources is real": (
        "if not cited or not set(cited) <= sent:",
        "if not set(cited) & sent:",
    ),
    "repeats a source": ("tuple(dict.fromkeys(cited))", "tuple(cited)"),
    "sorts the sources": ("tuple(dict.fromkeys(cited))", "tuple(sorted(set(cited)))"),
}


@pytest.mark.parametrize(
    ("number", "change"),
    [
        *(pytest.param(0, change, id=f"part 1 {name}") for name, change in PART_1_MISTAKES.items()),
        *(pytest.param(1, change, id=f"part 2 {name}") for name, change in PART_2_MISTAKES.items()),
    ],
)
def test_br007_a_common_mistake_does_not_solve_the_part(number: int, change: tuple[str, str]) -> None:
    for seed in MISTAKE_SEEDS:
        part = filled(seed).parts[number]
        right, wrong = change
        assert part.expected_solution.count(right) == 1
        code = part.expected_solution.replace(right, wrong)
        compile(code, "mistake", "exec")
        assert not solved(grade(part, code)), f"seed {seed}"


# Written with other means than the expected solution: no Pydantic in part 1, no sets in part 2.
OTHER_PART_1 = """
import dataclasses
import json
import re

import contract


def extract(message, model):
    record = next(v for v in vars(contract).values() if dataclasses.is_dataclass(v))
    category, level, summary, code = (field.name for field in dataclasses.fields(record))
    refused = ""
    for _ in range(contract.MAX_CALLS):
        refused = model(f"Mensagem:\\n{message}\\nResposta recusada, se houver:\\n{refused}")
        data = read(refused)
        if data is None or {category, level, summary, code} - data.keys():
            continue
        if not isinstance(data[category], str) or not isinstance(data[summary], str):
            continue
        values = [data[category].strip().casefold(), data[level], data[summary].strip(), data[code]]
        if values[0] not in contract.CATEGORIES or type(values[1]) is not int:
            continue
        if not 1 <= values[1] <= contract.MAX_LEVEL or not 1 <= len(values[2]) <= contract.MAX_SUMMARY:
            continue
        if values[3] is not None and (not isinstance(values[3], str) or values[3] not in message):
            continue
        return record(*values)
    raise contract.InvalidModelOutput


def read(text):
    for brace in re.finditer("{", text):
        try:
            return json.JSONDecoder().raw_decode(text[brace.start():])[0]
        except ValueError:
            pass
    return None
"""
OTHER_PART_2 = """
import re
from html import escape

import contract

PLAIN = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc")


def answer(question, documents, model):
    wanted = []
    for word in re.split("[^a-z0-9]+", question.lower().translate(PLAIN)):
        if len(word) > 3 and word not in wanted:
            wanted.append(word)
    ranked = []
    for place, document in enumerate(documents):
        found = re.split("[^a-z0-9]+", document.text.lower().translate(PLAIN))
        score = sum(1 for word in wanted if word in found)
        if score > 1:
            ranked.append((-score, place, document))
    ranked = [document for _, _, document in sorted(ranked, key=lambda r: r[:2])][: contract.MAX_DOCUMENTS]
    refusal = contract.Answer(contract.REFUSAL, ())
    if not ranked:
        return refusal
    blocks = [f'<document id="{d.doc_id}">{escape(d.text)}</document>' for d in ranked]
    text = model(" ".join([*blocks, question, "Sem resposta? Escreva", contract.NO_ANSWER])).strip()
    sources = []
    for cited in re.findall(r"\\[(.*?)\\]", text):
        if cited not in [d.doc_id for d in ranked]:
            return refusal
        if cited not in sources:
            sources.append(cited)
    return contract.Answer(text, tuple(sources)) if sources else refusal
"""


@pytest.mark.parametrize(("number", "code"), [(0, OTHER_PART_1), (1, OTHER_PART_2)])
def test_br004_another_right_solution_passes(number: int, code: str) -> None:
    for seed in SEEDS:
        part = filled(seed).parts[number]
        name = part.starter_code.split("def ")[1].split("(")[0]
        own = code.replace("def extract(", f"def {name}(").replace("def answer(", f"def {name}(")
        results = grade(part, own)
        assert results.passed, f"seed {seed}: {results.visible_error}"


# --- As the app runs it ---------------------------------------------------------------------------------


def test_br004_the_files_pass_under_the_sandbox_driver(tmp_path: Path) -> None:
    """Real pytest, a process per test file and the sandbox's pass code, without its isolation."""
    for number, part in enumerate(filled(1).parts):
        content = python_content(part)
        folder = tmp_path / str(number)
        folder.mkdir()
        tests = (*content.visible_tests, *content.hidden_tests)
        driver = SourceFile("driver.py", code_executor._PYTEST_DRIVER_SOURCE)
        solution = SourceFile(PYTHON_SOLUTION_MODULE, part.expected_solution)
        for source in (*content.files, *tests, driver, solution):
            (folder / source.path).write_text(source.content, encoding="utf-8")
        (folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        for test in tests:
            ended = subprocess.run(  # noqa: S603 (our own code and arguments)
                [sys.executable, "driver.py", test.path],
                cwd=folder,
                input="42\n",
                capture_output=True,
                text=True,
                check=False,
            )
            assert ended.returncode == 42, ended.stdout


def test_br004_a_part_fits_in_the_sandbox_command() -> None:
    for seed in SEEDS:
        for part in filled(seed).parts:
            command = code_executor.build_command(
                python_content(part), part.expected_solution, success=42, seconds=15
            )
            assert command is not None
            assert len(command) * 2 < code_executor.MAX_ARCHIVE_CHARS  # room for the candidate's own code


def test_br002_with_no_ai_the_app_gives_an_ai_engineer_challenge() -> None:
    generator = with_blueprints(make_settings(), None, SQL, InProcessCode())

    challenge = asyncio.run(generator.generate_challenge(Track.AI_ENGINEER))

    assert challenge == filled(challenge.seed)
