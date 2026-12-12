import { type SubmitOutcome, SubmitSolutionInputSchema } from "@/schemas/assessment";
import { ChallengeViewAnswerSchema, InterviewStepAnswerSchema, SubmitConflictSchema } from "@/schemas/assessmentJourney";
import { stepConflict } from "@/server/utils/assessmentStepConflict";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

/**
 * Sends the candidate's solutions, one query per part in part order: `POST /challenge/submit`. FastAPI runs
 * them in the isolated executor and keeps every result and test count (BR-003, BR-004); the browser learns
 * only where the assessment went, never a score. Sending the same solutions again is safe: FastAPI returns
 * what it stored without running them again.
 *
 * A 503 is ambiguous: the solutions may be stored with the first question missing (the AI failed), or not
 * run at all (every execution slot taken). The stored assessment decides: submitted when a submission is
 * stored (the interview then waits for its question), otherwise the 503 stays an error, to retry. Every other
 * refusal (422, 429 after 30 executions, 401, 404) stays an error with FastAPI's code.
 */
export const submitSolution = protectedProcedure
  .input(SubmitSolutionInputSchema)
  .mutation(async ({ ctx, input }): Promise<SubmitOutcome> => {
    try {
      await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/challenge/submit`,
        body: { assessmentId: input.sessionId, solutions: input.solutions },
        schema: InterviewStepAnswerSchema,
      });
      return { status: "submitted" };
    } catch (error) {
      const reason = stepConflict(error, SubmitConflictSchema);
      if (reason === "step_running") return { status: "running" };
      if (reason) return { status: reason };
      if (error instanceof ApiError && error.status === 503 && (await submissionStored(ctx, input.sessionId))) {
        return { status: "submitted" };
      }
      throw error;
    }
  });

async function submissionStored(ctx: Parameters<typeof callApi>[0], sessionId: string): Promise<boolean> {
  try {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${sessionId}`,
      schema: ChallengeViewAnswerSchema,
    });
    return view.submission !== null;
  } catch {
    // The read failed too: the original 503 is the answer, and the candidate sends again.
    return false;
  }
}
