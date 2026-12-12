// A node:test reporter for CI: writes one JSON line per test or suite result and, last, one line with the run's
// summary, for web_test_report.ts to check. It decides nothing itself. A record without its summary line means
// the run stopped before the end.
//
// Used through NODE_OPTIONS beside the spec reporter (see the web-tests job in .github/workflows/ci.yml):
//   --test-reporter=spec --test-reporter-destination=stdout
//   --test-reporter=<this file> --test-reporter-destination=<record file>
import { relative } from "node:path";

export default async function* record(source) {
  for await (const event of source) {
    if (event.type === "test:pass" || event.type === "test:fail") {
      const { name, nesting, file, skip, todo, details } = event.data;
      let status = event.type === "test:fail" ? "failed" : "passed";
      let reason = null;
      if (event.type === "test:pass" && skip !== undefined && skip !== false) {
        status = "skipped";
        reason = typeof skip === "string" ? skip : null;
      } else if (event.type === "test:pass" && todo !== undefined && todo !== false) {
        status = "todo";
        reason = typeof todo === "string" ? todo : null;
      }
      yield `${JSON.stringify({
        kind: details?.type === "suite" ? "suite" : "test",
        status,
        name,
        nesting,
        file: file ? relative(process.cwd(), file) : null,
        reason,
      })}\n`;
    } else if (event.type === "test:summary" && event.data.file === undefined) {
      // The run's own summary: the per-file summaries carry a file.
      const { counts, success } = event.data;
      yield `${JSON.stringify({ kind: "summary", counts, success })}\n`;
    }
  }
}
