import { AccountSchema, ChangePasswordInputSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { protectedProcedure } from "../../trpc";

/** Swaps the password; FastAPI ends the other sessions and renews this one's cookies (BR-022). */
export const changePassword = protectedProcedure
  .input(ChangePasswordInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/change-password`, body: input, schema: AccountSchema }),
  );
