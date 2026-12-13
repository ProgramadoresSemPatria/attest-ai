"""BR-002, BR-018: the Full Stack Engineer Blueprints, filled from several seeds, their tests run by Vitest.

The sandbox (ADR 0011) is not used: only the team's own code runs, with the Vitest of `apps/web`, the version
the sandbox installs. Many filled parts go in one Vitest run, for speed. Without `node` or
`apps/web/node_modules` the tests that run code are skipped; CI's PostgreSQL and live BFF job never skips
them.
"""

import asyncio
import json
import re
import subprocess
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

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
from src.domain.entities.report import PartResult
from src.domain.policies.challenge_shape import TYPESCRIPT_SOLUTION_MODULE
from src.domain.policies.score import is_solved
from src.domain.value_objects.track import Track
from src.infrastructure.ai.gemini_challenge import FullStackChallengePayload
from src.infrastructure.execution import code_executor, railway_sandbox
from src.infrastructure.execution.duckdb_executor import DuckDbExecutor
from src.main import with_blueprints
from tests.conftest import make_settings
from tests.live_stack import NODE, WEB_DIR

SEEDS = range(30)
RUN_SEEDS = range(10)  # each one runs 24 test files
MISTAKE_SEEDS = range(5)
SQL = DuckDbExecutor(timeout_seconds=10, memory_mb=256, max_rows=1000, max_concurrent=2)  # never called
VITEST = WEB_DIR / "node_modules" / "vitest"

runs_code = pytest.mark.skipif(
    NODE is None or not VITEST.is_dir(), reason="node or apps/web/node_modules is not installed"
)

type Case = tuple[TypeScriptPartContent, str]


def run_vitest(cases: Sequence[Case], *, isolate: bool = False) -> list[CodeResult]:
    """Run each case's tests on its code. `isolate` gives every file its own process, as the sandbox does."""
    assert NODE is not None
    with TemporaryDirectory() as name:
        root = Path(name).resolve()
        for index, (content, code) in enumerate(cases):
            folder = root / str(index)
            folder.mkdir()
            solution = SourceFile(TYPESCRIPT_SOLUTION_MODULE, code)
            for source in (*content.files, *content.visible_tests, *content.hidden_tests, solution):
                (folder / source.path).write_text(source.content, encoding="utf-8")
        # Nothing is installed beside the files, so the tests' own import of Vitest needs its address.
        alias = json.dumps({"vitest": (VITEST / "dist" / "index.js").as_posix()})
        config = f"export default {{ resolve: {{ alias: {alias} }}, test: {{ testTimeout: 2000 }} }};"
        (root / "vitest.config.mjs").write_text(config, encoding="utf-8")
        command = [NODE, str(VITEST / "vitest.mjs"), "run", "--reporter=json", "--outputFile=report.json"]
        ended = subprocess.run(  # noqa: S603 (our own code and arguments)
            [*command, f"--isolate={str(isolate).lower()}"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=300,
        )
        report = root / "report.json"
        assert report.is_file(), ended.stdout + ended.stderr
        files = json.loads(report.read_text(encoding="utf-8"))["testResults"]
        errors = {Path(file["name"]).relative_to(root).as_posix(): _error(file) for file in files}

    def result(index: int, content: TypeScriptPartContent) -> CodeResult:
        visible = [errors[f"{index}/{test.path}"] for test in content.visible_tests]
        hidden = [errors[f"{index}/{test.path}"] for test in content.hidden_tests]
        return CodeResult(
            visible=tuple(error is None for error in visible),
            hidden=tuple(error is None for error in hidden),
            visible_output="\n".join(error for error in visible if error),
        )

    return [result(index, content) for index, (content, _) in enumerate(cases)]


def _error(file: dict[str, object]) -> str | None:
    assert file["assertionResults"], f"a module did not load: {file['message']}"
    return None if file["status"] == "passed" else json.dumps(file, ensure_ascii=False)


class VitestCode:
    """A `CodeExecutor` with no isolation: only the team's code comes here."""

    async def run(self, content: PythonPartContent | TypeScriptPartContent, code: str) -> CodeResult:
        assert isinstance(content, TypeScriptPartContent)
        (result,) = await asyncio.to_thread(run_vitest, [(content, code)])
        return result


def filled(seed: int) -> GeneratedChallenge:
    return fill_challenge(CATALOG, Track.FULL_STACK_ENGINEER, seed)


def ts_content(part: ChallengePart) -> TypeScriptPartContent:
    assert isinstance(part.content, TypeScriptPartContent)
    return part.content


def solved(result: CodeResult) -> bool:
    return is_solved(PartResult(hidden_passed=sum(result.hidden), hidden_total=len(result.hidden)))


# --- Every seed gives a fair challenge ------------------------------------------------------------------


@runs_code
def test_br002_the_expected_solution_passes_and_the_starter_does_not_solve_the_part() -> None:
    parts = [part for seed in RUN_SEEDS for part in filled(seed).parts]

    for result in run_vitest([(ts_content(part), part.expected_solution) for part in parts]):
        assert all((*result.visible, *result.hidden)), result.visible_output
    for result in run_vitest([(ts_content(part), part.starter_code) for part in parts]):
        assert not all(result.visible)
        assert result.hidden.count(False) * 2 >= len(result.hidden)


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_a_filled_part_has_the_shape_asked_of_an_ai_written_one(seed: int) -> None:
    challenge = filled(seed)
    parts = []
    for part in challenge.parts:
        fields = asdict(part)
        content = fields.pop("content")
        fields.pop("answer_points")  # only a Blueprint has them
        parts.append({**fields, **content})

    FullStackChallengePayload.model_validate({"scenario": challenge.scenario, "parts": parts})


def _candidate_texts(part: ChallengePart) -> Iterator[str]:
    content = ts_content(part)
    yield from (part.statement, part.starter_code)
    yield from (source.content for source in (*content.files, *content.visible_tests))


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_no_gap_is_left_unfilled(seed: int) -> None:
    challenge = filled(seed)
    for part in challenge.parts:
        hidden = (test.content for test in ts_content(part).hidden_tests)
        points = sum(part.answer_points, ())
        texts = (*_candidate_texts(part), part.expected_solution, *part.prepared_questions, *points, *hidden)
        # A `$` before a letter is a gap; the one the solutions keep ends a regular expression.
        assert not any(re.search(r"\$[A-Za-z_{$]", text) for text in (challenge.scenario, *texts))


@pytest.mark.parametrize("seed", SEEDS)
def test_br002_nothing_the_candidate_sees_carries_a_hidden_test(seed: int) -> None:
    for part in filled(seed).parts:
        content = ts_content(part)
        hidden = [test.content for test in content.hidden_tests]
        assert len(set(hidden)) == len(hidden)
        shown = "\n".join(_candidate_texts(part))
        for test in content.hidden_tests:
            assert test.path not in shown
            for line in test.content.splitlines():
                if line.startswith("test("):
                    assert line not in shown


def test_br002_two_assessments_in_a_row_get_different_names_and_data() -> None:
    challenges = [filled(seed) for seed in range(100)]

    assert len({c.scenario for c in challenges}) > 5
    for part in range(3):
        assert len({c.parts[part].content for c in challenges}) == 100
        assert len({c.parts[part].starter_code for c in challenges}) >= 3


# --- A common mistake never solves a part (BR-004, BR-007) ----------------------------------------------

# Each one is the expected solution with the piece on the left changed to the one on the right. A word in
# capitals with a trailing underscore is one of the part's drawn names.
type Changes = tuple[tuple[str, str], ...]

PART_1_MISTAKES: dict[str, Changes] = {
    "breaks on a body that is not an object": (
        ('return { ok: false, errors: ["body"] };', 'throw new Error("body");'),
    ),
    "takes a list for an object": ((" && !Array.isArray(value)", ""),),
    "keeps the e-mail as it was written": ((".trim().toLowerCase()", ""),),
    "takes any text with an @": ((r"/^[^\s@]+@[^\s@]+$/.test(email)", 'email.includes("@")'),),
    "takes an empty list": (("value.length < 1 || ", ""),),
    "takes a list of any size": ((" || value.length > MAX_ITEMS", ""),),
    "refuses the longest list": (("value.length > MAX_ITEMS", "value.length >= MAX_ITEMS"),),
    "sells what is closed": ((" && entry.active", ""),),
    "takes a repeated code": (("seen.add(", "seen.delete("),),
    "takes a fraction": ((" && Number.isInteger(value)", ""),),
    "converts a quantity in text": (
        ('typeof value === "number" && Number.isInteger(value)', "Number.isInteger(Number(value))"),
    ),
    "takes zero": (("value >= 1", "value >= 0"),),
    "takes any quantity": ((" && value <= MAX_QUANTITY", ""),),
    "refuses the highest quantity": (("value <= MAX_QUANTITY", "value < MAX_QUANTITY"),),
    "stops at the first error": (
        (
            'if (email === null) errors.push("email");',
            'if (email === null) return { ok: false, errors: ["email"] };',
        ),
    ),
    "uses the price of the body": (
        ("unitPriceCents: known.priceCents", "unitPriceCents: item.unitPriceCents ?? known.priceCents"),
    ),
    "copies every field of an item": (("items.push({ ", "items.push({ ...item, "),),
    "copies every field of the body": (("value: { email,", "value: { ...body, email,"),),
    "leaves the quantity out of the total": (("item.quantity * item.unitPriceCents", "item.unitPriceCents"),),
}

PART_2_MISTAKES: dict[str, Changes] = {
    "shows everybody's records": (("record.OWNER_ === session.OWNER_", "true"),),
    "trusts the owner in the URL": (("session.OWNER_", "(query.OWNER_ ?? session.OWNER_)"),),
    "counts everybody's records": (("total: visible.length", "total: records.length"),),
    "counts only the page": (("total: visible.length", "total: page.length"),),
    "shows the private field": (("page.map(summarize)", "page"),),
    "sorts the list it received": (
        ("const visible = records\n", "const visible = records.sort(newestFirst)\n"),
    ),
    "puts the oldest first": (("a.createdAt < b.createdAt ? 1", "a.createdAt > b.createdAt ? 1"),),
    "leaves a tie as it came": (("return a.id < b.id ? -1 : 1;", "return 0;"),),
    "puts the highest id first": (("a.id < b.id ? -1 : 1", "a.id < b.id ? 1 : -1"),),
    "takes any number for a limit": ((r"/^\d+$/.test(value) ? Number(value) : 0", "Number(value)"),),
    "takes a limit of any size": ((" || limit > MAX_LIMIT", ""),),
    "refuses the highest limit": (("limit > MAX_LIMIT", "limit >= MAX_LIMIT"),),
    "gives a next page after a full last one": (("start + limit < visible.length", "page.length === limit"),),
    "skips an item after the cursor": (("=== cursor) + 1", "=== cursor) + 2"),),
    "goes back to the start on an unknown cursor": (
        ('if (cursor !== undefined && start === 0) throw new InvalidQuery("cursor inválido");', ""),
    ),
    "tells that the cursor is somebody else's": (
        (
            '"cursor inválido"',
            'records.some((record) => record.id === cursor) ? "de outra pessoa" : "não existe"',
        ),
    ),
    "ignores the status": (("status === undefined || record.status === status", "true"),),
    "takes a status that does not exist": (
        ("if (status !== undefined && !STATUSES.includes(status)) ", "if (false) "),
    ),
}

PART_3_MISTAKES: dict[str, Changes] = {
    "takes a send with no key": (('if (key.trim() === "") ', "if (false) "),),
    "takes a key of spaces": (('key.trim() === ""', 'key === ""'),),
    "shares a key between owners": (("JSON.stringify([OWNER_, key])", "key"),),
    "looks for the key and only saves it at the end": (
        ("if (!(await store.reserve(id, fingerprint))) {", "if (await store.find(id)) {"),
        ("await store.finish(", "await store.reserve(id, fingerprint);\n  await store.finish("),
    ),
    "ignores that the data changed": (("entry.fingerprint !== fingerprint", "false"),),
    "compares only one of the fields": (("[TARGET_, AMOUNT_]", "[AMOUNT_]"),),
    "compares the fields in the order they came": (
        ("JSON.stringify([TARGET_, AMOUNT_])", "JSON.stringify(request)"),
    ),
    "sees a conflict only after the end": (("if (entry && ", "if (entry?.record && "),),
    "answers a conflict while it runs": (('{ status: "in_progress" }', '{ status: "conflict" }'),),
    "answers a repeated send as a new one": (('status: "repeated"', 'status: "created"'),),
    "keeps the key after the provider failed": (("await store.release(id);", ""),),
    "hides the error of the provider": (("throw error;", 'return { status: "in_progress" };'),),
    "asks the provider again on its own": (
        ("= await provider(request);", "= await provider(request).catch(() => provider(request));"),
    ),
    "frees the key when only the save failed": (
        (
            "await store.finish(id, record);",
            "await store.finish(id, record).catch(async (e) => { await store.release(id); throw e; });",
        ),
    ),
}

# Where each part's drawn names are, in its starter code or contract.
NAMES = (
    {
        "CODE_": r"interface CatalogItem {\n  (\w+):",
        "ITEMS_": r"  email: string;\n  (\w+):",
    },
    {"OWNER_": r"interface Session {\n  (\w+):", "TITLE_": r'"id" \| "(\w+)"'},
    {
        "OWNER_": r"Request {\n  (\w+):",
        "TARGET_": r"Request {\n.*\n  (\w+):",
        "AMOUNT_": r"Request {\n.*\n.*\n  (\w+):",
    },
)


def named(number: int, part: ChallengePart, code: str) -> str:
    """`code` with the part's drawn names in place of the words that stand for them."""
    text = part.starter_code + ts_content(part).files[0].content
    for word, pattern in {"FUNCTION_": r"function (\w+)\(", **NAMES[number]}.items():
        found = re.search(pattern, text)
        assert found, word
        code = code.replace(word, found[1])
    return code


@runs_code
@pytest.mark.parametrize("number", range(3))
def test_br007_a_common_mistake_does_not_solve_the_part(number: int) -> None:
    mistakes = (PART_1_MISTAKES, PART_2_MISTAKES, PART_3_MISTAKES)[number]
    labels, cases = [], []
    for seed in MISTAKE_SEEDS:
        part = filled(seed).parts[number]
        for label, changes in mistakes.items():
            code = part.expected_solution
            for change in changes:
                right, wrong = (named(number, part, piece) for piece in change)
                assert code.count(right) == 1, f"{label}: {right}"
                code = code.replace(right, wrong)
            labels.append(f"seed {seed}: {label}")
            cases.append((ts_content(part), code))

    results = run_vitest(cases)

    assert [label for label, result in zip(labels, results, strict=True) if solved(result)] == []


# Written with other means than the expected solution.
OTHER_PART_1 = """
import * as contract from "./contract";

export function FUNCTION_(body: any, catalog: readonly contract.CatalogItem[]): contract.Result {
  if (Object.prototype.toString.call(body) !== "[object Object]") return { ok: false, errors: ["body"] };
  const errors = new Set<string>();
  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  const pieces = email.split("@");
  if (pieces.length !== 2 || pieces.includes("") || /\\s/.test(email)) errors.add("email");
  const list = Array.isArray(body.ITEMS_) ? body.ITEMS_ : [];
  if (list.length === 0 || list.length > contract.MAX_ITEMS) {
    return { ok: false, errors: [...errors, "ITEMS_"] };
  }
  const open = new Map(catalog.filter((entry) => entry.active).map((entry) => [entry.CODE_, entry]));
  const items = [];
  let totalCents = 0;
  for (const [index, item] of list.entries()) {
    if (Object.prototype.toString.call(item) !== "[object Object]") {
      errors.add(`ITEMS_[${index}]`);
      continue;
    }
    const known = open.get(item.CODE_);
    if (!known || list.slice(0, index).some((other: any) => other?.CODE_ === item.CODE_)) {
      errors.add(`ITEMS_[${index}].CODE_`);
    }
    const allowed = Array.from({ length: contract.MAX_QUANTITY }, (_, place) => place + 1);
    if (!allowed.includes(item.quantity)) errors.add(`ITEMS_[${index}].quantity`);
    const unitPriceCents = known?.priceCents ?? 0;
    items.push({ CODE_: item.CODE_, quantity: item.quantity, unitPriceCents });
    totalCents += unitPriceCents * item.quantity;
  }
  if (errors.size > 0) return { ok: false, errors: [...errors] };
  return { ok: true, value: { email, ITEMS_: items, totalCents } };
}
"""
OTHER_PART_2 = """
import * as contract from "./contract";

export function FUNCTION_(session: contract.Session, query: contract.Query, records: any[]): contract.Page {
  const allowed = Array.from({ length: contract.MAX_LIMIT }, (_, index) => String(index + 1));
  const { limit = String(contract.DEFAULT_LIMIT), cursor, status } = query;
  if (!allowed.includes(limit)) throw new contract.InvalidQuery("limit");
  if (status !== undefined && !contract.STATUSES.some((known) => known === status)) {
    throw new contract.InvalidQuery("status");
  }
  const mine = [];
  for (const record of records) {
    if (record.OWNER_ !== session.OWNER_ || (status ?? record.status) !== record.status) continue;
    mine.push({ id: record.id, TITLE_: record.TITLE_, status: record.status, createdAt: record.createdAt });
  }
  mine.sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt) || (a.id > b.id ? 1 : -1));
  const total = mine.length;
  if (cursor !== undefined) {
    const place = mine.map((item) => item.id).indexOf(cursor);
    if (place < 0) throw new contract.InvalidQuery("cursor");
    mine.splice(0, place + 1);
  }
  const items = mine.splice(0, Number(limit));
  return { items, total, nextCursor: mine.length > 0 ? items[items.length - 1].id : null };
}
"""
OTHER_PART_3 = """
import * as contract from "./contract";

export function FUNCTION_(
  key: string,
  request: any,
  store: contract.Store,
  provider: contract.Provider,
): Promise<contract.Outcome> {
  if (!/\\S/.test(key)) return Promise.reject(new contract.MissingKey());
  const id = `${request.OWNER_}/${key}`;
  const data = `${request.AMOUNT_} ${request.TARGET_}`;
  return store.reserve(id, data).then(async (first): Promise<contract.Outcome> => {
    if (first) {
      const receipt = await provider(request).catch((error) =>
        store.release(id).then(() => Promise.reject(error)),
      );
      await store.finish(id, { ...request, receipt });
      return { status: "created", record: { ...request, receipt } };
    }
    const saved = await store.find(id);
    if (saved === null) return { status: "in_progress" };
    if (saved.fingerprint !== data) return { status: "conflict" };
    if (saved.record === null) return { status: "in_progress" };
    return { status: "repeated", record: saved.record };
  });
}
"""


@runs_code
def test_br004_another_right_solution_passes() -> None:
    cases = [
        (ts_content(part), named(number, part, code))
        for seed in RUN_SEEDS
        for number, (part, code) in enumerate(
            zip(filled(seed).parts, (OTHER_PART_1, OTHER_PART_2, OTHER_PART_3), strict=True)
        )
    ]
    for index, result in enumerate(run_vitest(cases)):
        assert all((*result.visible, *result.hidden)), f"part {index % 3 + 1}: {result}"


# --- As the app runs it ---------------------------------------------------------------------------------


@runs_code
def test_br004_each_file_passes_in_a_process_of_its_own() -> None:
    parts = filled(1).parts
    for result in run_vitest([(ts_content(part), part.expected_solution) for part in parts], isolate=True):
        assert all((*result.visible, *result.hidden)), result.visible_output


@runs_code
def test_br004_this_vitest_is_the_one_the_sandbox_installs() -> None:
    version = json.loads((VITEST / "package.json").read_text(encoding="utf-8"))["version"]
    assert any(f"vitest@{version}" in command for command in railway_sandbox.TEMPLATE)


def test_br004_a_part_fits_in_the_sandbox_command() -> None:
    for seed in SEEDS:
        for part in filled(seed).parts:
            command = code_executor.build_command(
                ts_content(part), part.expected_solution, success=0, seconds=15
            )
            assert command is not None
            assert len(command) * 2 < code_executor.MAX_ARCHIVE_CHARS  # room for the candidate's own code


@runs_code
def test_br002_with_no_ai_the_app_gives_a_full_stack_challenge() -> None:
    generator = with_blueprints(make_settings(), None, SQL, VitestCode())

    challenge = asyncio.run(generator.generate_challenge(Track.FULL_STACK_ENGINEER))

    assert challenge == filled(challenge.seed)
