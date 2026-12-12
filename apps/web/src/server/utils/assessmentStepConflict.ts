import type { z } from "zod";

import { ERROR_CODES } from "@/constants/errorCodes";
import { ApiError, BAD_RESPONSE } from "@/server/utils/fastapi/errors";

/**
 * FastAPI's 409 `ASSESSMENT_STEP_CONFLICT` with a reason this step documents, or null for any other error,
 * which the caller rethrows as an error (an outage stays an error, never a result). A step conflict with an
 * unknown reason is an answer outside the contract (502).
 */
export function stepConflict<T extends string>(error: unknown, reasons: z.ZodType<T>): T | null {
  if (!(error instanceof ApiError) || error.status !== 409 || error.code !== ERROR_CODES.ASSESSMENT_STEP_CONFLICT) return null;
  const reason = reasons.safeParse(error.details.reason);
  if (!reason.success) throw BAD_RESPONSE();
  return reason.data;
}
