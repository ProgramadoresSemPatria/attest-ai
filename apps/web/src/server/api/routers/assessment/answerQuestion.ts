import { TRPCError } from "@trpc/server";

import { AnswerQuestionInputSchema, InterviewSchema } from "@/schemas/assessment";

import { protectedProcedure } from "../../trpc";
import { answerSampleQuestion, sampleInterview } from "./sampleInterview";

/**
 * Answers the current question and returns the next one, or the end. An answer to any other question, or after
 * the end, is refused with CONFLICT (BR-006).
 */
export const answerQuestion = protectedProcedure
  .input(AnswerQuestionInputSchema)
  .output(InterviewSchema)
  .mutation(({ input }) => {
    const current = sampleInterview(input.sessionId);
    // Over, or not the question being asked (a retry after a lost answer, another tab): refuse, never record it twice.
    if (current.status === "finished" || current.question.number !== input.number) {
      throw new TRPCError({ code: "CONFLICT", message: "This question was already answered." });
    }
    return answerSampleQuestion(input.sessionId);
  });