import { EmailInputSchema, MessageSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** Same answer for a known and an unknown e-mail (BR-013). */
export const forgotPassword = publicProcedure
  .input(EmailInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/forgot-password`, body: input, schema: MessageSchema }),
  );
