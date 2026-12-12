import { z } from "zod";

import { type Challenge, ChallengeSchema } from "@/schemas/assessment";
import { ChallengeViewAnswerSchema } from "@/schemas/assessmentJourney";
import { toChallenge } from "@/server/utils/assessmentChallenge";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * The challenge screen's data: `GET /assessment/{id}`, the logged-in candidate's own assessment (another
 * account's answers 404, like an unknown id). Only the scenario and each part's statement, starter code and
 * visible tables reach the browser, or where the assessment went next when it is no longer open.
 */
export const getChallenge = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(ChallengeSchema)
  .query(async ({ ctx, input }): Promise<Challenge> => {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${input.sessionId}`,
      schema: ChallengeViewAnswerSchema,
    });
    return toChallenge(view);
  });
