import type { AssessmentStatus, Challenge, ChallengePart } from "@/schemas/assessment";
import type { AssessmentAnswer } from "@/schemas/assessmentJourney";
import { BAD_RESPONSE } from "@/server/utils/fastapi/errors";

/** Statuses after the challenge, before the interview ends: the interview is next. */
const INTERVIEW_NEXT: ReadonlySet<AssessmentStatus> = new Set(["submitted", "interviewing"]);

/**
 * FastAPI's stored assessment as the challenge screen reads it, from its status alone (`docs/assessment-api.md`,
 * "Statuses"). In progress with nothing submitted: the challenge, its parts numbered in the order their codes
 * are sent, each field copied one by one (BR-002). Submitted or interviewing: the interview is next. Pending,
 * passed, not passed or abandoned: the results are next. An open challenge without its scenario or parts is
 * outside the contract.
 */
export function toChallenge(view: AssessmentAnswer): Challenge {
  const { id, track, status } = view;
  if (status === "generating") return { status: "generating", id, track };
  if (INTERVIEW_NEXT.has(status) || (status === "in_progress" && view.submission !== null)) {
    return { status: "submitted", id, track };
  }
  if (status !== "in_progress") return { status: "ended", id, track };
  if (view.scenario === null || view.parts.length === 0) throw BAD_RESPONSE();
  return {
    status: "open",
    id,
    track,
    deadline: view.deadline,
    scenario: view.scenario,
    parts: view.parts.map((part, index): ChallengePart => {
      const base = { number: index + 1, statement: part.statement, starterCode: part.starter_code };
      if (part.kind === "sql") {
        return {
          kind: "sql",
          ...base,
          tables: part.tables.map((table) => ({
            name: table.name,
            columns: table.columns.map((column) => ({ name: column.name, type: column.sql_type })),
            previewRows: table.rows,
          })),
        };
      }
      return {
        kind: part.kind,
        ...base,
        files: part.files.map((file) => ({ path: file.path, content: file.content })),
        visibleTests: part.visible_tests.map((file) => ({ path: file.path, content: file.content })),
      };
    }),
  };
}
