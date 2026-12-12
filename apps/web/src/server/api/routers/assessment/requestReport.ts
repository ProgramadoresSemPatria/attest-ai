import { type ReportOutcome, ReportConflictSchema, ReportScoresSchema, ResultsInputSchema } from "@/schemas/assessmentResults";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";
import { stepConflict } from "@/server/utils/assessmentStepConflict";

/**
 * The report's three scores (BR-007): FastAPI grades them once, after the interview ends, and returns the
 * stored ones on every later call. A mutation because FastAPI's route is a POST behind the origin check.
 * No AI provider answering is a 503 error: the assessment stays pending and the same call resumes it (BR-006).
 */
export const requestReport = protectedProcedure
  .input(ResultsInputSchema)
  .mutation(async ({ ctx, input }): Promise<ReportOutcome> => {
    try {
      const report = await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/assessment/report`,
        body: { assessmentId: input.sessionId },
        schema: ReportScoresSchema,
      });
      return { status: "ready", report };
    } catch (error) {
      const reason = stepConflict(error, ReportConflictSchema);
      if (reason) return { status: "conflict", reason };
      throw error;
    }
  });
