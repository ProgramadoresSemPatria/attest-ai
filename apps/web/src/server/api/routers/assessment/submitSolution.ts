import { ERROR_CODES } from "@/constants/errorCodes";
import { type SubmitOutcome, SubmitSolutionInputSchema } from "@/schemas/assessment";
import { AssessmentAnswerSchema, InterviewStepAnswerSchema, SubmitConflictSchema } from "@/schemas/assessmentJourney";
import { toChallenge } from "@/server/utils/assessmentChallenge";
import { stepConflict } from "@/server/utils/assessmentStepConflict";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

/**
 * Sends the candidate's codes, one per part in part order, blank ones included, and the browser's telemetry
 * when there is any (BR-005): `POST /challenge/submit`.
 * FastAPI runs them in isolation and keeps every result and test count (BR-003, BR-004); a blank part, or one
 * left as its starter code, is unanswered. The browser learns only where the assessment went, never a score:
 * the interview, or the results when the submission ended it (no part answered). Sending the same codes again
 * is safe: FastAPI returns what it stored without running them again.
 *
 * A 503 is ambiguous: the codes may be stored with the first question missing (no AI answered), or not run at
 * all (every execution slot taken, nothing stored). The stored assessment decides; when nothing is stored, or
 * it cannot be read, the 503 stays an error, to send again. Every other refusal (422, 401, 404) stays an error
 * with FastAPI's code.
 */
export const submitSolution = protectedProcedure
  .input(SubmitSolutionInputSchema)
  .mutation(async ({ ctx, input }): Promise<SubmitOutcome> => {
    const { telemetry } = input;
    try {
      const step = await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/challenge/submit`,
        body: {
          assessment_id: input.sessionId,
          parts: input.solutions,
          ...(telemetry && {
            telemetry: {
              paste_count: telemetry.pasteCount,
              pasted_snippets: telemetry.pastedSnippets,
              tab_switches: telemetry.tabSwitches,
              time_spent_seconds: telemetry.timeSpentSeconds,
            },
          }),
        },
        schema: InterviewStepAnswerSchema,
      });
      return { status: step.interview_finished ? "finished" : "submitted" };
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.code === ERROR_CODES.ASSESSMENT_FINISHED) {
        return { status: "finished" };
      }
      const reason = stepConflict(error, SubmitConflictSchema);
      if (reason === "step_running") return { status: "running" };
      if (reason) return { status: reason };
      if (error instanceof ApiError && error.status === 503) {
        const stored = await storedOutcome(ctx, input.sessionId);
        if (stored) return stored;
      }
      throw error;
    }
  });

async function storedOutcome(ctx: Parameters<typeof callApi>[0], sessionId: string): Promise<SubmitOutcome | null> {
  try {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${encodeURIComponent(sessionId)}`,
      schema: AssessmentAnswerSchema,
    });
    const next = toChallenge(view).status;
    if (next === "submitted") return { status: "submitted" };
    if (next === "ended") return { status: "finished" };
    return null;
  } catch {
    // The read failed too: the original 503 is the answer, and the candidate sends again.
    return null;
  }
}
