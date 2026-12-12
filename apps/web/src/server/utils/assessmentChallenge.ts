import type { Challenge } from "@/schemas/assessment";
import type { ChallengeViewAnswer } from "@/schemas/assessmentJourney";

/**
 * FastAPI's stored assessment as the challenge screen reads it. Ended (any status but in progress): the
 * results are next. Submitted (a solution is stored): the interview is next. Otherwise the challenge, its
 * parts numbered in the order their solutions are sent, each field copied one by one (BR-002).
 */
export function toChallenge(view: ChallengeViewAnswer): Challenge {
  const { assessmentId: id, track } = view;
  if (view.status !== "in_progress") return { status: "ended", id, track };
  if (view.submission !== null) return { status: "submitted", id, track };
  return {
    status: "open",
    id,
    track,
    scenario: view.challenge.scenario,
    parts: view.challenge.parts.map((part, index) => ({
      number: index + 1,
      statement: part.statement,
      starterCode: part.starterCode,
      tables: part.tables.map((table) => ({
        name: table.name,
        columns: table.columns.map((column) => ({ name: column.name, type: column.sqlType })),
        previewRows: table.rows,
      })),
    })),
  };
}
