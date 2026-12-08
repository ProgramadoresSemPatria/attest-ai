"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { Controller, useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { PasswordInput } from "@/components/common/passwordInput";
import { SubmitButton } from "@/components/common/submitButton";
import { ROUTES } from "@/constants/routes";
import { useResetPassword } from "@/hooks/useResetPassword";
import { type ResetPasswordValues, ResetPasswordValuesSchema } from "@/schemas/auth";
import { getErrorMessage } from "@/utils/errorMessage";
import { clearPendingEmail } from "@/utils/pendingEmail";

import { CodeInput } from "./codeInput";
import { PasswordRequirements } from "./passwordRequirements";
import { ResendCodeButton } from "./resendCodeButton";

type ResetPasswordFormProps = {
  /** The e-mail the code went to; null when this tab no longer knows it and it must be typed. */
  pendingEmail: string | null | undefined;
};

export function ResetPasswordForm({ pendingEmail }: ResetPasswordFormProps) {
  const router = useRouter();
  const resetPassword = useResetPassword();
  const {
    control,
    register,
    handleSubmit,
    trigger,
    getValues,
    formState: { errors, isSubmitted },
  } = useForm<ResetPasswordValues>({
    // A known pending e-mail replaces the field, which is then not shown.
    resolver: (values, context, options) =>
      zodResolver(ResetPasswordValuesSchema)({ ...values, email: pendingEmail ?? values.email }, context, options),
    defaultValues: { email: "", code: "", newPassword: "" },
  });
  const newPassword = useWatch({ control, name: "newPassword" });

  // Registered before the code so it comes first when a submit focuses the first invalid field,
  // even though it only appears after hydration (when the pending e-mail turns out to be unknown).
  const emailField = register("email");

  function onSubmit(values: ResetPasswordValues) {
    resetPassword.mutate(values, {
      onSuccess: () => {
        clearPendingEmail();
        toast.success("Senha alterada. Entre com a nova senha; as outras sessões foram encerradas.");
        router.replace(ROUTES.LOGIN);
      },
    });
  }

  async function emailForResend(): Promise<string | null> {
    if (pendingEmail) return pendingEmail;
    return (await trigger("email", { shouldFocus: true })) ? getValues("email").trim() : null;
  }

  return (
    <>
      <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
        {pendingEmail === null ? (
          <FormField
            id="reset-email"
            label="E-mail"
            type="email"
            autoComplete="email"
            error={errors.email?.message}
            {...emailField}
          />
        ) : null}
        <Controller
          control={control}
          name="code"
          render={({ field, fieldState }) => (
            <FormField
              id="reset-code"
              label="Código de 6 dígitos"
              description="O código vale por 10 minutos."
              error={fieldState.error?.message}
              render={(fieldControl) => <CodeInput {...fieldControl} {...field} />}
            />
          )}
        />
        <FormField
          id="reset-password"
          label="Nova senha"
          error={errors.newPassword?.message}
          description={<PasswordRequirements password={newPassword} showErrors={isSubmitted} />}
          render={(fieldControl) => (
            <PasswordInput {...fieldControl} autoComplete="new-password" {...register("newPassword")} />
          )}
        />
        <FormError message={resetPassword.isError ? getErrorMessage(resetPassword.error) : null} />
        <p className="text-sm text-muted-foreground">Ao salvar, a conta sai de todos os dispositivos conectados.</p>
        <SubmitButton pending={resetPassword.isPending}>Salvar nova senha</SubmitButton>
      </form>
      <ResendCodeButton flow="reset" getEmail={emailForResend} />
    </>
  );
}
