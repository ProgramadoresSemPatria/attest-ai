import { SubmissionSchema, SubmitSolutionInputSchema } from "@/schemas/assessment";

import { protectedProcedure } from "../../trpc";

/**
 * Sends the candidate's solution, every part at once (BR-020). Sample answer for now: FastAPI's submit route stays off until SQL runs in
 * the isolated executor (BR-003). Then only this file changes, and any score stays on the server (BR-004).
 */
export const submitSolution = protectedProcedure
  .input(SubmitSolutionInputSchema)
  .output(SubmissionSchema)
  .mutation(() => ({ status: "interviewing" as const }));
