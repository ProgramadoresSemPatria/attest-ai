// Checks a CI web test run and writes its summary (Markdown on stdout, for $GITHUB_STEP_SUMMARY).
//
// Usage: node web_test_report.ts --record FILE --root DIR --outcome success|failure|cancelled|skipped
//
// FILE is what node_test_record.mjs wrote; DIR is the web app (its tests are DIR/tests/**/*.test.{ts,tsx}).
// Exits 1, with a one-line reason per problem on stderr and in the summary, unless all of these hold:
// - the test step succeeded;
// - the record exists, every line is JSON, and its last line is the run's summary (a record cut short means the
//   run stopped before the end);
// - the summary has no failed or cancelled test;
// - every test file on disk reported at least one test or suite of its own. node:test reports a file that
//   registers no test, or that ends early (`process.exit(0)` in a test), as a single passing entry named after
//   the file, which would otherwise count as a pass;
// - at least one test ran: skipped and todo tests did not run. Some skips are fine, e.g. the opt-in suites that
//   need PostgreSQL or a browser; the summary lists every skip with its reason, so none reads as executed.
//
// A failed test step stays failed whatever this script does; it never turns a failure into a success.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { parseArgs } from "node:util";

interface Result {
  kind: "test" | "suite";
  status: "passed" | "failed" | "skipped" | "todo";
  name: string;
  nesting: number;
  file: string | null;
  reason: string | null;
}

interface Summary {
  kind: "summary";
  counts: { tests: number; failed: number; passed: number; cancelled: number; skipped: number; todo: number };
  success: boolean;
}

const TEST_FILE = /\.test\.tsx?$/;

const { values } = parseArgs({
  options: {
    record: { type: "string" },
    root: { type: "string" },
    outcome: { type: "string" },
  },
});
if (!values.record || !values.root || !values.outcome) {
  console.error("usage: web_test_report.ts --record FILE --root DIR --outcome OUTCOME");
  process.exit(2);
}
const root = values.root;
const problems: string[] = [];

if (values.outcome !== "success") problems.push(`the test step did not succeed (outcome: ${values.outcome})`);

const { results, summary } = readRecord(values.record);
const expected = testFiles(root);

if (summary) {
  if (summary.counts.failed > 0) problems.push(`${summary.counts.failed} test(s) failed`);
  if (summary.counts.cancelled > 0) problems.push(`${summary.counts.cancelled} test(s) were cancelled`);
}

if (expected.length === 0) problems.push(`no test file under ${join(root, "tests")}`);

// A top-level entry named after its own file: the file reported nothing of its own.
const placeholders = results.filter((r) => r.nesting === 0 && r.kind === "test" && r.file !== null && r.name === r.file);
for (const placeholder of placeholders) {
  if (placeholder.status === "passed") {
    problems.push(`${placeholder.file} reported no test of its own: it registers none or ended early`);
  }
}
const ownResults = results.filter((r) => !placeholders.includes(r));
for (const file of expected) {
  if (!ownResults.some((r) => r.file === file)) problems.push(`${file} reported no test or suite`);
}

const tests = results.filter((r) => r.kind === "test" && !placeholders.includes(r));
const executed = tests.filter((r) => r.status === "passed" || r.status === "failed");
// A skipped suite never runs its tests: it is listed with the skipped tests.
const notRun = results.filter((r) => r.status === "skipped" || r.status === "todo");
if (summary && executed.length === 0) problems.push("no test ran: every test was skipped or todo");

const verdict = problems.length === 0 ? "passed" : "FAILED";
const passed = executed.filter((r) => r.status === "passed").length;
const failed = results.filter((r) => r.status === "failed" && r.kind === "test").length;
const skipped = notRun.filter((r) => r.status === "skipped");
const todo = notRun.filter((r) => r.status === "todo");

const out: string[] = [];
out.push(`### Web tests: ${verdict}\n`);
out.push(`Test step outcome: \`${values.outcome}\`\n`);
out.push("| test files | tests run | passed | failed | skipped (not run) | todo (not run) |");
out.push("|---|---|---|---|---|---|");
out.push(`| ${expected.length} | ${executed.length} | ${passed} | ${failed} | ${skipped.length} | ${todo.length} |\n`);
if (notRun.length > 0) {
  out.push("Not run (an opt-in suite that needs a service shows here, never as executed):\n");
  for (const r of notRun) {
    out.push(`- ${r.status} ${r.kind}: \`${r.file ?? "?"}\` › ${escape(r.name)}${r.reason ? `: ${escape(r.reason)}` : ""}`);
  }
  out.push("");
}
const failures = results.filter((r) => r.status === "failed" && !(r.kind === "suite"));
if (failures.length > 0) {
  out.push("Failed:\n");
  for (const r of failures) out.push(`- \`${r.file ?? "?"}\` › ${escape(r.name)}`);
  out.push("");
}
for (const problem of problems) {
  out.push(`- ${problem}`);
  console.error(`web test report check: ${problem}`);
}
console.log(out.join("\n"));
process.exit(problems.length === 0 ? 0 : 1);

function readRecord(path: string): { results: Result[]; summary: Summary | null } {
  if (!existsSync(path)) {
    problems.push("no test record: the test run did not get as far as writing it");
    return { results: [], summary: null };
  }
  const lines = readFileSync(path, "utf8").split("\n").filter((line) => line !== "");
  const results: Result[] = [];
  let summary: Summary | null = null;
  for (const [index, line] of lines.entries()) {
    let entry: Result | Summary;
    try {
      entry = JSON.parse(line) as Result | Summary;
    } catch {
      problems.push(`test record line ${index + 1} is not JSON`);
      return { results, summary: null };
    }
    if (entry.kind === "summary") {
      if (index !== lines.length - 1) problems.push("test record has entries after its summary");
      summary = entry;
    } else {
      results.push(entry);
    }
  }
  if (!summary) problems.push("test record has no summary: the run stopped before the end");
  return { results, summary };
}

function testFiles(dir: string): string[] {
  const tests = join(dir, "tests");
  if (!existsSync(tests)) return [];
  return (readdirSync(tests, { recursive: true }) as string[])
    .filter((name) => TEST_FILE.test(name))
    .map((name) => relative(dir, join(tests, name)).split(sep).join("/"))
    .sort();
}

function escape(text: string): string {
  return text.replace(/[|`<>\n]/g, (c) => (c === "\n" ? " " : `\\${c}`));
}
