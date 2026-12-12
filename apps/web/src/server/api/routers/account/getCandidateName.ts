import { CandidateNameResponseSchema } from "@/schemas/candidateName";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/** The logged-in candidate's own name, or null; FastAPI reads only the session's account. */
export const getCandidateName = protectedProcedure.query(({ ctx }) =>
  callApi(ctx, { method: "GET", path: `${API_PREFIX}/account/name`, schema: CandidateNameResponseSchema }),
);
