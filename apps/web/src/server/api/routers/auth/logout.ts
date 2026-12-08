import { NoContentSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** Ends this session; FastAPI clears the cookies. */
export const logout = publicProcedure.mutation(({ ctx }) =>
  callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/logout`, schema: NoContentSchema }),
);
