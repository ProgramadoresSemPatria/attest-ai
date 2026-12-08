import { VerifyEmailInputSchema, AccountSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** A right code confirms the e-mail and opens a session. */
export const verifyEmail = publicProcedure
  .input(VerifyEmailInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/verify-email`, body: input, schema: AccountSchema }),
  );
