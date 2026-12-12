import { z } from "zod";

import { InterviewSchema } from "@/schemas/assessment";
import { InterviewViewAnswerSchema } from "@/schemas/assessmentJourney";
import { toInterview } from "@/server/utils/assessmentInterview";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * The current interview question, or where the interview is instead, read from FastAPI's stored assessment
 * (BR-006). Only the session's own assessment: another account's answers 404, like an unknown one. A read
 * only: a missing question is asked for again by `askQuestion`, a POST behind FastAPI's origin check.
 */
export const getInterview = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(InterviewSchema)
  .query(async ({ ctx, input }) => {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${input.sessionId}`,
      schema: InterviewViewAnswerSchema,
    });
    return toInterview(view);
  });
