import { type PartRun, PartRunSchema, RunPartInputSchema } from "@/schemas/assessment";
import { ExecuteAnswerSchema } from "@/schemas/assessmentJourney";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * Runs one part's code on its visible data or tests, without submitting: `POST /challenge/execute` (BR-019).
 * FastAPI runs it in isolation and answers only what the visible checks show; nothing is stored as the
 * candidate's answer. Every refusal stays an error with FastAPI's code: the 30 runs spent (429
 * `TOO_MANY_ATTEMPTS`, which never blocks the submission), an assessment that ended (409 `ASSESSMENT_FINISHED`),
 * a busy executor or a broken part (503).
 */
export const runPart = protectedProcedure
  .input(RunPartInputSchema)
  .output(PartRunSchema)
  .mutation(async ({ ctx, input }): Promise<PartRun> => {
    const run = await callApi(ctx, {
      method: "POST",
      path: `${API_PREFIX}/challenge/execute`,
      body: { assessment_id: input.sessionId, part: input.part, code: input.code },
      schema: ExecuteAnswerSchema,
    });
    return { visiblePass: run.visible_pass, error: run.error, rows: run.rows, truncated: run.truncated };
  });
