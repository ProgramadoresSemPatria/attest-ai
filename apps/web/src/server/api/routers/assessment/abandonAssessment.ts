import { AbandonConflictSchema, AbandonedAnswerSchema, AbandonInputSchema, type AbandonOutcome } from "@/schemas/assessmentJourney";
import { stepConflict } from "@/server/utils/assessmentStepConflict";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * Abandons the candidate's own assessment (BR-014): it counts as not passed and never issues a certificate.
 * FastAPI decides; one that already ended keeps its result, answered as a conflict outcome.
 */
export const abandonAssessment = protectedProcedure
  .input(AbandonInputSchema)
  .mutation(async ({ ctx, input }): Promise<AbandonOutcome> => {
    try {
      await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/assessment/abandon`,
        body: { assessmentId: input.sessionId },
        schema: AbandonedAnswerSchema,
      });
      return { status: "abandoned" };
    } catch (error) {
      const reason = stepConflict(error, AbandonConflictSchema);
      if (reason) return { status: "conflict", reason };
      throw error;
    }
  });
