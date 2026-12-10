import { ProvidersSchema } from "@/schemas/auth";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { publicProcedure } from "../../trpc";

/** The login providers that are on (BR-016). FastAPI leaves out a provider without credentials. */
export const getProviders = publicProcedure.query(({ ctx }) =>
  callApi(ctx, { method: "GET", path: `${API_PREFIX}/auth/providers`, schema: ProvidersSchema }),
);
