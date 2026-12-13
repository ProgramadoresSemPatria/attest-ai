import { AccountAssessmentsAnswerSchema, type AssessmentOverview, AssessmentOverviewSchema } from "@/schemas/assessmentOverview";
import { toOverview } from "@/server/utils/assessmentOverview";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/**
 * The dashboard's data: `GET /assessment`, the logged-in candidate's own assessment in progress, the finished
 * ones newest first, and each track's availability by the server's start rule (BR-001, BR-014). Read only;
 * nothing here decides whether a track opens. Certificates come from `certificate.listMine`.
 */
export const getOverview = protectedProcedure
  .output(AssessmentOverviewSchema)
  .query(async ({ ctx }): Promise<AssessmentOverview> => {
    const answer = await callApi(ctx, {
      method: "GET",
      path: `${API_PREFIX}/assessment`,
      schema: AccountAssessmentsAnswerSchema,
    });
    return toOverview(answer);
  });
