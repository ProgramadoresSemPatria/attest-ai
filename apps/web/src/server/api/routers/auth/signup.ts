import { CredentialsInputSchema, MessageSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** Same answer for a new and a known e-mail (BR-011). */
export const signup = publicProcedure
  .input(CredentialsInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/sign-up`, body: input, schema: MessageSchema }),
  );
