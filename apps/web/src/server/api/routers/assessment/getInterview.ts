import { z } from "zod";

import { InterviewSchema } from "@/schemas/assessment";

import { protectedProcedure } from "../../trpc";
import { sampleInterview } from "./sampleInterview";

/** The current interview question, or the end. Sample data for now: only this file changes for the API. */
export const getInterview = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(InterviewSchema)
  .query(({ input }) => sampleInterview(input.sessionId));