import { z } from "zod";

import { ChallengeAssessmentSchema } from "@/schemas/assessment";

import { protectedProcedure } from "../../trpc";
import { SAMPLE_CHALLENGE } from "./sampleChallenge";

/** The challenge screen's data. Sample data for now: when FastAPI has the route, only this file changes. */
export const getChallenge = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(ChallengeAssessmentSchema)
  .query(({ input }) => ({ ...SAMPLE_CHALLENGE, id: input.sessionId }));