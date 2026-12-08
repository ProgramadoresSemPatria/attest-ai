import { EmailInputSchema, MessageSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** Same answer whether or not a verification is pending (BR-011). */
export const resendVerification = publicProcedure
  .input(EmailInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/resend-verification`, body: input, schema: MessageSchema }),
  );
