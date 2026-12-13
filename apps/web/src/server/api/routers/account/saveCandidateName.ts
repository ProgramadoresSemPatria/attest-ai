import { z } from "zod";

import { ERROR_CODES } from "@/constants/errorCodes";
import {
  CandidateNameInputSchema,
  CandidateNameRuleSchema,
  type SaveCandidateNameResult,
  StoredCandidateNameSchema,
} from "@/schemas/candidateName";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError, BAD_RESPONSE } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

const SavedNameSchema = z.strictObject({ name: StoredCandidateNameSchema });

/**
 * Saves the name exactly as typed. A name FastAPI refuses comes back as `refused` with its rule; anything
 * else that fails (session, outage, unexpected answer) stays an error. The name is never logged.
 */
export const saveCandidateName = protectedProcedure
  .input(CandidateNameInputSchema)
  .mutation(async ({ ctx, input }): Promise<SaveCandidateNameResult> => {
    try {
      const saved = await callApi(ctx, {
        method: "PUT",
        path: `${API_PREFIX}/account/name`,
        body: { name: input.name },
        schema: SavedNameSchema,
      });
      return { status: "saved", name: saved.name };
    } catch (error) {
      if (error instanceof ApiError && error.status === 422 && error.code === ERROR_CODES.INVALID_CANDIDATE_NAME) {
        const rule = CandidateNameRuleSchema.safeParse(error.details.rule);
        if (!rule.success) throw BAD_RESPONSE();
        return { status: "refused", rule: rule.data };
      }
      throw error;
    }
  });
