import {
  AccountSchema,
  CredentialsInputSchema,
  EmailInputSchema,
  MessageSchema,
  NoContentSchema,
  ResetPasswordInputSchema,
  VerifyEmailInputSchema,
} from "@/features/auth/schemas";
import { callApi } from "@/services/api/client";
import { API_PREFIX } from "@/services/api/config";
import { ApiError } from "@/services/api/errors";

import { publicProcedure, router } from "../init";

const AUTH = `${API_PREFIX}/auth` as const;

/** Mirrors FastAPI's `/api/v1/auth` routes one to one; FastAPI owns every auth rule. */
export const authRouter = router({
  session: publicProcedure.query(async ({ ctx }) => {
    try {
      return await callApi(ctx, { method: "GET", path: `${AUTH}/session`, schema: AccountSchema });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null;
      throw error;
    }
  }),

  signUp: publicProcedure
    .input(CredentialsInputSchema)
    .mutation(({ ctx, input }) =>
      callApi(ctx, { method: "POST", path: `${AUTH}/sign-up`, body: input, schema: MessageSchema }),
    ),

  resendVerification: publicProcedure.input(EmailInputSchema).mutation(({ ctx, input }) =>
    callApi(ctx, {
      method: "POST",
      path: `${AUTH}/resend-verification`,
      body: input,
      schema: MessageSchema,
    }),
  ),

  verifyEmail: publicProcedure
    .input(VerifyEmailInputSchema)
    .mutation(({ ctx, input }) =>
      callApi(ctx, { method: "POST", path: `${AUTH}/verify-email`, body: input, schema: AccountSchema }),
    ),

  login: publicProcedure
    .input(CredentialsInputSchema)
    .mutation(({ ctx, input }) =>
      callApi(ctx, { method: "POST", path: `${AUTH}/login`, body: input, schema: AccountSchema }),
    ),

  logout: publicProcedure.mutation(({ ctx }) =>
    callApi(ctx, { method: "POST", path: `${AUTH}/logout`, schema: NoContentSchema }),
  ),

  forgotPassword: publicProcedure.input(EmailInputSchema).mutation(({ ctx, input }) =>
    callApi(ctx, {
      method: "POST",
      path: `${AUTH}/forgot-password`,
      body: input,
      schema: MessageSchema,
    }),
  ),

  resetPassword: publicProcedure.input(ResetPasswordInputSchema).mutation(({ ctx, input }) =>
    callApi(ctx, {
      method: "POST",
      path: `${AUTH}/reset-password`,
      body: input,
      schema: MessageSchema,
    }),
  ),
});
