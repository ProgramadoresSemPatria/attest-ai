import { CredentialsInputSchema, AccountSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** Opens a session; FastAPI sets the cookies (BR-012). */
export const login = publicProcedure
  .input(CredentialsInputSchema)
  .mutation(({ ctx, input }) =>
    callApi(ctx, { method: "POST", path: `${API_PREFIX}/auth/login`, body: input, schema: AccountSchema }),
  );
