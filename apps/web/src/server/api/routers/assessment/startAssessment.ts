import { z } from "zod";

import { ERROR_CODES } from "@/constants/errorCodes";
import { StartAssessmentInputSchema, StartedAnswerSchema, type StartOutcome } from "@/schemas/assessmentJourney";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError, BAD_RESPONSE } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

const AssessmentIdSchema = z.uuid();
const OpensAtSchema = z.iso.datetime({ offset: true });

/**
 * Starts an assessment on a track (BR-001): FastAPI generates the challenge, stores it and answers its id.
 * The two BR-014 refusals the candidate acts on are outcomes: an assessment already open (go to it) and the
 * track's waiting period (when it opens). Every other refusal (track unavailable, BR-010's limit, no AI)
 * stays an error with FastAPI's code. A mutation: FastAPI's route is a POST behind the origin check.
 */
export const startAssessment = protectedProcedure
  .input(StartAssessmentInputSchema)
  .mutation(async ({ ctx, input }): Promise<StartOutcome> => {
    try {
      const started = await callApi(ctx, {
        method: "POST",
        path: `${API_PREFIX}/challenge/generate`,
        body: { track: input.track },
        schema: StartedAnswerSchema,
      });
      return { status: "started", assessmentId: started.assessmentId };
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) throw error;
      if (error.code === ERROR_CODES.ASSESSMENT_IN_PROGRESS) {
        const id = AssessmentIdSchema.safeParse(error.details.assessmentId);
        if (!id.success) throw BAD_RESPONSE();
        return { status: "in_progress", assessmentId: id.data };
      }
      if (error.code === ERROR_CODES.TRACK_WAITING_PERIOD) {
        const opensAt = OpensAtSchema.safeParse(error.details.opensAt);
        if (!opensAt.success) throw BAD_RESPONSE();
        return { status: "waiting_period", opensAt: opensAt.data };
      }
      throw error;
    }
  });
