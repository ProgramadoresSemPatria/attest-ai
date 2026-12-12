import { AnswerQuestionInputSchema, InterviewSchema } from "@/schemas/assessment";
import { InterviewStepAnswerSchema, InterviewViewAnswerSchema } from "@/schemas/assessmentJourney";
import { openTurn, toInterview } from "@/server/utils/assessmentInterview";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * Answers the open question and returns the next one, or the end (BR-006). The turn is the one FastAPI has
 * open, read just before; FastAPI checks it again, stores the answer once and refuses an answer after the
 * end (`INTERVIEW_OVER`, an answer sent after the end goes to FastAPI so that it refuses it) or to another
 * turn. Waiting or not submitted, the answer is not sent: either the last answer is stored and its next
 * question is missing (FastAPI answered 503 after storing it), so the question is asked for again, or no
 * solution is in, which FastAPI's own refusal says. Every refusal and outage stays an error with its code.
 */
export const answerQuestion = protectedProcedure
  .input(AnswerQuestionInputSchema)
  .output(InterviewSchema)
  .mutation(async ({ ctx, input }) => {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${input.sessionId}`,
      schema: InterviewViewAnswerSchema,
    });
    const where = toInterview(view).status;
    // Waiting or not submitted: the answer is not sent; FastAPI writes the missing question or refuses.
    if (where === "waiting" || where === "not_submitted") {
      const step = await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/interview/question`,
        body: { assessmentId: input.sessionId },
        schema: InterviewStepAnswerSchema,
      });
      return toInterview(step.assessment);
    }
    // The open turn; after the end, the turn after the last, which FastAPI refuses with INTERVIEW_OVER.
    const turn = openTurn(view)?.turn ?? (view.turns.at(-1)?.turn ?? 0) + 1;
    const step = await callApi(ctx, {
      method: "POST",
      path: `${API_PREFIX}/interview/respond`,
      body: { assessmentId: input.sessionId, turn, answer: input.answer },
      schema: InterviewStepAnswerSchema,
    });
    return toInterview(step.assessment);
  });
