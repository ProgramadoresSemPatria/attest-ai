import { AssessmentResultsSchema, AssessmentViewAnswerSchema, ResultsInputSchema } from "@/schemas/assessmentResults";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * The logged-in candidate's own assessment, as the results page needs it: status, why it was not
 * passed, whether the interview ended, and the stored report and feedback, or null until each exists. FastAPI reads only the session's
 * account: another account's assessment answers the same 404 as an unknown one. The challenge, the
 * submission and the interview turns are dropped here and never reach the browser.
 */
export const getResults = protectedProcedure
  .input(ResultsInputSchema)
  .output(AssessmentResultsSchema)
  .query(async ({ ctx, input }) => {
    const view = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment/${input.sessionId}`,
      schema: AssessmentViewAnswerSchema,
    });
    return {
      assessmentId: view.id,
      track: view.track,
      status: view.status,
      createdAt: view.started_at,
      notPassedReasons: view.not_passed_reasons,
      interviewFinished: view.interview_finished,
      report: view.report,
      feedback: view.feedback,
    };
  });
