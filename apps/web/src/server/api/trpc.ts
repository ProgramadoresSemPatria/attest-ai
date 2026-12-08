import { initTRPC, TRPCError } from "@trpc/server";
import type { TRPC_ERROR_CODE_KEY } from "@trpc/server/rpc";

import type { ApiCallContext } from "@/server/utils/fastapi/client";
import { hasSessionCookie } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

export type Context = ApiCallContext;

const STATUS_TO_CODE: Record<number, TRPC_ERROR_CODE_KEY> = {
  400: "BAD_REQUEST",
  401: "UNAUTHORIZED",
  403: "FORBIDDEN",
  404: "NOT_FOUND",
  409: "CONFLICT",
  422: "UNPROCESSABLE_CONTENT",
  429: "TOO_MANY_REQUESTS",
  502: "BAD_GATEWAY",
  503: "SERVICE_UNAVAILABLE",
  504: "GATEWAY_TIMEOUT",
};

const t = initTRPC.context<Context>().create({
  errorFormatter({ shape, error }) {
    // FastAPI's error code (e.g. EMAIL_NOT_VERIFIED) lets screens react without parsing text.
    const apiCode = error.cause instanceof ApiError ? error.cause.code : null;
    return { ...shape, data: { ...shape.data, apiCode } };
  },
});

/** FastAPI decides every auth answer; this only turns its status into the matching tRPC code. */
const fromApiErrors = t.middleware(async ({ next }) => {
  const result = await next();
  if (!result.ok && result.error.cause instanceof ApiError) {
    const cause = result.error.cause;
    throw new TRPCError({
      code: STATUS_TO_CODE[cause.status] ?? "INTERNAL_SERVER_ERROR",
      message: cause.message,
      cause,
    });
  }
  return result;
});

/** Saves a round trip when there is no session cookie at all; FastAPI still checks the token. */
const requireSessionCookie = t.middleware(({ ctx, next }) => {
  if (!hasSessionCookie(ctx.forwardHeaders.get("cookie") ?? "")) {
    throw new TRPCError({ code: "UNAUTHORIZED", message: "Log in to continue." });
  }
  return next();
});

export const router = t.router;
export const publicProcedure = t.procedure.use(fromApiErrors);
export const protectedProcedure = publicProcedure.use(requireSessionCookie);
