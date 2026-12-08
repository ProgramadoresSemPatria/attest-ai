import { AccountSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

import { publicProcedure } from "../../trpc";

/** The logged-in account, or null when FastAPI says there is no session (401). */
export const getSession = publicProcedure.query(async ({ ctx }) => {
  try {
    return await callApi(ctx, { method: "GET", path: `${API_PREFIX}/auth/session`, schema: AccountSchema });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
});
