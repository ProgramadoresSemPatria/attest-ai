import { FeedbackConflictSchema, type FeedbackOutcome, FeedbackSchema, ResultsInputSchema } from "@/schemas/assessmentResults";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";
import { stepConflict } from "@/server/utils/assessmentStepConflict";

/**
 * The private feedback (BR-015): written once after the report, returned as stored afterwards. A failed
 * feedback keeps the report; a 503 leaves it pending and the same call resumes it (BR-006).
 */
export const requestFeedback = protectedProcedure
  .input(ResultsInputSchema)
  .mutation(async ({ ctx, input }): Promise<FeedbackOutcome> => {
    try {
      const feedback = await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/assessment/feedback`,
        body: { assessmentId: input.sessionId },
        schema: FeedbackSchema,
      });
      return { status: "ready", feedback };
    } catch (error) {
      const reason = stepConflict(error, FeedbackConflictSchema);
      if (reason) return { status: "conflict", reason };
      throw error;
    }
  });
