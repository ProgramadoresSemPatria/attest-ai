import { ResetPasswordInputSchema, MessageSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** A right code sets the new password and ends every session of the account (BR-013). */
export const resetPassword = publicProcedure
  .input(ResetPasswordInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/reset-password`, body: input, schema: MessageSchema }),
  );
