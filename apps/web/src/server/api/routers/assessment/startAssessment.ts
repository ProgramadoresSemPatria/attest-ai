import { randomUUID } from "node:crypto";

import { ERROR_CODES } from "@/constants/errorCodes";
import { OPEN_TRACKS } from "@/constants/tracks";
import { StartAssessmentInputSchema, StartedAssessmentSchema } from "@/schemas/assessment";
import { ApiError } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

/** How long the sample takes, so the screen shows its "generating" state as it will with the real AI. */
const SAMPLE_GENERATION_MS = 1500;

/**
 * Starts an assessment on the chosen track. Sample answer for now: FastAPI's generate route stores nothing
 * and answers a placeholder id, so the challenge screen could not open it. When the API stores the
 * assessment, only this file changes. A closed track is refused here too, with the code the API uses.
 */
export const startAssessment = protectedProcedure
  .input(StartAssessmentInputSchema)
  .output(StartedAssessmentSchema)
  .mutation(async ({ input }) => {
    if (!OPEN_TRACKS.has(input.track)) {
      throw new ApiError(400, ERROR_CODES.CHALLENGE_TRACK_UNAVAILABLE, "This track has no challenge yet.");
    }
    await new Promise((resolve) => setTimeout(resolve, SAMPLE_GENERATION_MS));
    return { sessionId: randomUUID() };
  });
