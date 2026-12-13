import { ERROR_CODES } from "@/constants/errorCodes";
import { AbandonedAnswerSchema, AbandonInputSchema, type AbandonOutcome } from "@/schemas/assessmentJourney";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

/**
 * Abandons the candidate's own assessment (BR-014): it counts as not passed and never issues a certificate.
 * FastAPI decides; one that already ended keeps its result, answered `ASSESSMENT_FINISHED` and returned as a
 * conflict outcome. Another account's assessment is FastAPI's 404, kept an error.
 */
export const abandonAssessment = protectedProcedure
  .input(AbandonInputSchema)
  .mutation(async ({ ctx, input }): Promise<AbandonOutcome> => {
    try {
      await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/assessment/${encodeURIComponent(input.sessionId)}/abandon`,
        schema: AbandonedAnswerSchema,
      });
      return { status: "abandoned" };
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.code === ERROR_CODES.ASSESSMENT_FINISHED) {
        return { status: "conflict", reason: "finished" };
      }
      throw error;
    }
  });
