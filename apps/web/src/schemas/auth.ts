import { z } from "zod";

import { FIELD_ERRORS } from "@/constants/errorCodes";
import { isPasswordValid } from "@/utils/passwordRules";

// Field shapes shared by the BFF's tRPC inputs and the forms. The messages are what a form shows.

export const EmailSchema = z
  .email({ error: FIELD_ERRORS.EMAIL_INVALID })
  .max(320, { error: FIELD_ERRORS.EMAIL_INVALID });
export const PasswordSchema = z
  .string()
  .min(1, { error: FIELD_ERRORS.PASSWORD_REQUIRED })
  .max(128, { error: FIELD_ERRORS.PASSWORD_TOO_LONG });
export const CodeSchema = z.string().regex(/^\d{6}$/, { error: FIELD_ERRORS.CODE_INVALID });

// API inputs and answers (BFF ↔ FastAPI).

export const CredentialsInputSchema = z.object({ email: EmailSchema, password: PasswordSchema });
export const EmailInputSchema = z.object({ email: EmailSchema });
export const VerifyEmailInputSchema = z.object({ email: EmailSchema, code: CodeSchema });
export const ResetPasswordInputSchema = z.object({
  email: EmailSchema,
  code: CodeSchema,
  newPassword: PasswordSchema,
});

export const ChangePasswordInputSchema = z.object({ currentPassword: PasswordSchema, newPassword: PasswordSchema });

export const AccountSchema = z.object({
  id: z.uuid(),
  email: z.string(),
  emailVerified: z.boolean(),
  /** False for an account created through Google or GitHub that never set one (BR-022). */
  hasPassword: z.boolean(),
});

export const MessageSchema = z.object({ message: z.string() });

/** The login providers that are on (BR-016); a provider without credentials is left out. */
export const IdentityProviderSchema = z.enum(["google", "github"]);
export const ProvidersSchema = z.object({ providers: z.array(IdentityProviderSchema) });

/** A 204 answer: no body at all. */
export const NoContentSchema = z.undefined();

export type CredentialsInput = z.infer<typeof CredentialsInputSchema>;
export type EmailInput = z.infer<typeof EmailInputSchema>;
export type VerifyEmailInput = z.infer<typeof VerifyEmailInputSchema>;
export type ResetPasswordInput = z.infer<typeof ResetPasswordInputSchema>;
export type ChangePasswordInput = z.infer<typeof ChangePasswordInputSchema>;
export type Account = z.infer<typeof AccountSchema>;
export type Message = z.infer<typeof MessageSchema>;
export type IdentityProvider = z.infer<typeof IdentityProviderSchema>;
export type Providers = z.infer<typeof ProvidersSchema>;

// Forms. Their output is what the mutation sends: the e-mail is trimmed first.

const FormEmailSchema = z.string().trim().pipe(EmailSchema);

/** A new password on sign-up and reset: must pass every rule of the policy, like the API. */
const NewPasswordSchema = PasswordSchema.refine(isPasswordValid, { error: FIELD_ERRORS.PASSWORD_WEAK });

/** The current password on login: only required, FastAPI checks the rest. */
export const LoginValuesSchema = z.object({ email: FormEmailSchema, password: PasswordSchema });
export const SignupValuesSchema = z.object({ email: FormEmailSchema, password: NewPasswordSchema });
export const ForgotPasswordValuesSchema = z.object({ email: FormEmailSchema });
export const VerifyEmailValuesSchema = z.object({ email: FormEmailSchema, code: CodeSchema });
export const ResetPasswordValuesSchema = z.object({
  email: FormEmailSchema,
  code: CodeSchema,
  newPassword: NewPasswordSchema,
});
/** The current password is only required, as on login. */
export const ChangePasswordValuesSchema = z.object({ currentPassword: PasswordSchema, newPassword: NewPasswordSchema });

export type LoginValues = z.infer<typeof LoginValuesSchema>;
export type SignupValues = z.infer<typeof SignupValuesSchema>;
export type ForgotPasswordValues = z.infer<typeof ForgotPasswordValuesSchema>;
export type VerifyEmailValues = z.infer<typeof VerifyEmailValuesSchema>;
export type ChangePasswordValues = z.infer<typeof ChangePasswordValuesSchema>;
export type ResetPasswordValues = z.infer<typeof ResetPasswordValuesSchema>;
