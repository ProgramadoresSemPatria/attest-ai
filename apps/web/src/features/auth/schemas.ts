import { z } from "zod";

const EmailSchema = z.email().max(320);
const PasswordSchema = z.string().min(1).max(128);
const CodeSchema = z.string().regex(/^\d{6}$/);

export const CredentialsInputSchema = z.object({ email: EmailSchema, password: PasswordSchema });
export const EmailInputSchema = z.object({ email: EmailSchema });
export const VerifyEmailInputSchema = z.object({ email: EmailSchema, code: CodeSchema });
export const ResetPasswordInputSchema = z.object({
  email: EmailSchema,
  code: CodeSchema,
  newPassword: PasswordSchema,
});

export const AccountSchema = z.object({
  id: z.uuid(),
  email: z.string(),
  emailVerified: z.boolean(),
});

export const MessageSchema = z.object({ message: z.string() });

/** A 204 answer: no body at all. */
export const NoContentSchema = z.undefined();

export type CredentialsInput = z.infer<typeof CredentialsInputSchema>;
export type EmailInput = z.infer<typeof EmailInputSchema>;
export type VerifyEmailInput = z.infer<typeof VerifyEmailInputSchema>;
export type ResetPasswordInput = z.infer<typeof ResetPasswordInputSchema>;
export type Account = z.infer<typeof AccountSchema>;
export type Message = z.infer<typeof MessageSchema>;
