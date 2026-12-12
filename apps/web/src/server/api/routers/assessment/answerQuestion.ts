import { TRPCError } from "@trpc/server";

import { AnswerQuestionInputSchema, InterviewSchema } from "@/schemas/assessment";

import { protectedProcedure } from "../../trpc";
import { answerSampleQuestion, sampleInterview } from "./sampleInterview";

/** Answers the current question and returns the next one, or the end. An answer after the end is refused (BR-006). */
export const answerQuestion = protectedProcedure
  .input(AnswerQuestionInputSchema)
  .output(InterviewSchema)
  .mutation(({ input }) => {
    if (sampleInterview(input.sessionId).status === "finished") {
      throw new TRPCError({ code: "CONFLICT", message: "The interview is over." });
    }
    return answerSampleQuestion(input.sessionId);
  });