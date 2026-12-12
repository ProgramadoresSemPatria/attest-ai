import { AnswerQuestionInputSchema, InterviewSchema } from "@/schemas/assessment";
import { InterviewStepAnswerSchema } from "@/schemas/assessmentJourney";
import { toInterview } from "@/server/utils/assessmentInterview";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * Answers the question the screen shows and returns the next one, or the end (BR-006). The question's
 * `number` is FastAPI's `turn`: FastAPI stores the answer once, resumes the same answer to the same turn
 * (after a 503 that stored it), and refuses an answer to any other turn or after the end with a 409, which
 * the screen reads as "already answered" and reloads where the interview is. Every refusal and outage stays
 * an error with its code.
 */
export const answerQuestion = protectedProcedure
  .input(AnswerQuestionInputSchema)
  .output(InterviewSchema)
  .mutation(async ({ ctx, input }) => {
    const step = await callApi(ctx, {
      method: "POST",
      path: `${API_PREFIX}/interview/respond`,
      body: { assessment_id: input.sessionId, turn: input.number, answer: input.answer },
      schema: InterviewStepAnswerSchema,
    });
    return toInterview(step.assessment);
  });
