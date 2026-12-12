import { z } from "zod";

import { InterviewSchema } from "@/schemas/assessment";
import { InterviewStepAnswerSchema } from "@/schemas/assessmentJourney";
import { toInterview } from "@/server/utils/assessmentInterview";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * Asks FastAPI for the question that is missing (`waiting`): after a solution or an answer was stored but
 * the AI failed to write the next question (BR-006). FastAPI writes it once; while another request writes it
 * the answer is a step conflict, and with no AI it is a 503, both errors: the same call resumes it.
 */
export const askQuestion = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(InterviewSchema)
  .mutation(async ({ ctx, input }) => {
    const step = await callApi(ctx, {
      method: "POST",
      path: `${API_PREFIX}/interview/question`,
      body: { assessment_id: input.sessionId },
      schema: InterviewStepAnswerSchema,
    });
    return toInterview(step.assessment);
  });
