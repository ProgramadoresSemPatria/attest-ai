"""Checks a CI pytest run and writes its summary (Markdown on stdout, for $GITHUB_STEP_SUMMARY).

Usage: pytest_report.py --junit FILE --completion FILE --outcome success|failure|cancelled|skipped

Exits 1, with a one-line reason per problem on stderr and in the summary, unless all of these hold:
- the pytest step succeeded;
- the completion record from `ci_pytest_completion` exists, is well formed and has exit status 0;
- every selected test reached an outcome (catches `pytest.exit(returncode=0)` and similar early stops; a
  missing record catches `os._exit(0)`);
- at least one test ran, that is, not every selected test was skipped (some skips are fine, e.g. the
  PostgreSQL variants when no PostgreSQL is configured);
- the JUnit XML exists, parses, has `<testsuite>` elements with whole, non-negative `tests`, `failures`,
  `errors` and `skipped` counts, and failures + errors + skipped never exceeds tests.

JUnit counting, as pytest writes it: an xfailed test counts as `skipped` and an xpassed test (non-strict) as
passed; a strict xpass is a failure. A test that passes and then errors in teardown counts once, as an error,
while pytest's console shows it as both passed and errored. The completion record counts xfailed tests apart
from skipped ones, so "executed" below includes xfailed tests: they ran.

A failed pytest step stays failed whatever this script does; it never turns a failure into a success.
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

COUNTS = ("tests", "failures", "errors", "skipped")
RECORD_FIELDS = ("collected", "deselected", "selected", "finished", "skipped", "xfailed", "exitstatus")
WHOLE_NUMBER = re.compile(r"[0-9]+")


def read_junit(path: Path, problems: list[str]) -> dict[str, int] | None:
    if not path.is_file():
        problems.append("no JUnit report: pytest did not get as far as writing it")
        return None
    try:
        # Written by pytest earlier in the same job, not by a third party; Python's expat also caps entity
        # expansion and ElementTree never fetches external entities.
        root = ET.parse(path).getroot()  # noqa: S314
    except ET.ParseError as error:
        problems.append(f"JUnit report unreadable: {error}")
        return None
    if root.tag not in ("testsuites", "testsuite"):
        problems.append(f"JUnit report has an unexpected root element <{root.tag}>")
        return None
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites:
        problems.append("JUnit report has no <testsuite>")
        return None
    totals = dict.fromkeys(COUNTS, 0)
    for suite in suites:
        for key in COUNTS:
            value = suite.get(key)
            if value is None or not WHOLE_NUMBER.fullmatch(value):
                problems.append(f"JUnit <testsuite> has an invalid {key} count: {value!r}")
                return None
            totals[key] += int(value)
    if totals["failures"] + totals["errors"] + totals["skipped"] > totals["tests"]:
        problems.append("JUnit counts are inconsistent: failures + errors + skipped exceed tests")
        return None
    return totals


def read_record(path: Path, problems: list[str]) -> dict[str, int] | None:
    if not path.is_file():
        problems.append("no completion record: the pytest process ended before its session finished")
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        problems.append(f"completion record unreadable: {error}")
        return None
    if not isinstance(record, dict) or any(
        type(record.get(field)) is not int or record[field] < 0 for field in RECORD_FIELDS
    ):
        problems.append("completion record is malformed")
        return None
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--completion", type=Path, required=True)
    parser.add_argument("--outcome", required=True)
    args = parser.parse_args()

    problems: list[str] = []
    if args.outcome != "success":
        problems.append(f"the pytest step ended with outcome {args.outcome!r}")
    junit = read_junit(args.junit, problems)
    record = read_record(args.completion, problems)

    executed = None
    if record is not None:
        executed = record["finished"] - record["skipped"]
        if record["exitstatus"] != 0:
            problems.append(f"pytest exit status {record['exitstatus']}")
        if record["finished"] < record["selected"]:
            problems.append(
                f"pytest stopped early: {record['finished']} of {record['selected']} selected tests"
                " reached an outcome"
            )
        if record["selected"] == 0:
            problems.append("no tests selected")
        elif record["finished"] == record["selected"] and executed <= 0:
            problems.append("every selected test was skipped: nothing was verified")

    verdict = "passed" if not problems else "FAILED"
    print(f"### API tests: {verdict}\n")
    print(f"pytest step outcome: `{args.outcome}`\n")
    if record is not None:
        print("| collected | deselected | selected | reached an outcome | executed | skipped | xfailed |")
        print("|---|---|---|---|---|---|---|")
        print(
            f"| {record['collected']} | {record['deselected']} | {record['selected']} | {record['finished']}"
            f" | {executed} | {record['skipped']} | {record['xfailed']} |\n"
        )
    if junit is not None:
        passed = junit["tests"] - junit["failures"] - junit["errors"] - junit["skipped"]
        print("JUnit report (xfailed counts as skipped; a teardown error counts as an error, not a pass):\n")
        print("| passed | failed | errors | skipped |\n|---|---|---|---|")
        print(f"| {passed} | {junit['failures']} | {junit['errors']} | {junit['skipped']} |\n")
    for problem in problems:
        print(f"- {problem}")
        print(f"pytest report check: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
