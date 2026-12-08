"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { SubmitButton } from "@/components/common/submitButton";
import { useVerifyEmail } from "@/hooks/useVerifyEmail";
import { type VerifyEmailValues, VerifyEmailValuesSchema } from "@/schemas/auth";
import { getErrorMessage } from "@/utils/errorMessage";
import { clearPendingEmail } from "@/utils/pendingEmail";

import { CodeInput } from "./codeInput";
import { ResendCodeButton } from "./resendCodeButton";

type VerifyEmailFormProps = {
  pendingEmail: string | null | undefined;
};

/** A right code confirms the e-mail and opens a session; the page then sends the person home. */
export function VerifyEmailForm({ pendingEmail }: VerifyEmailFormProps) {
  const verifyEmail = useVerifyEmail();
  const {
    control,
    register,
    handleSubmit,
    trigger,
    getValues,
    formState: { errors },
  } = useForm<VerifyEmailValues>({
    resolver: (values, context, options) =>
      zodResolver(VerifyEmailValuesSchema)({ ...values, email: pendingEmail ?? values.email }, context, options),
    defaultValues: { email: "", code: "" },
  });

  // Registered before the code so it comes first when a submit focuses the first invalid field,
  // even though it only appears after hydration (when the pending e-mail turns out to be unknown).
  const emailField = register("email");

  function onSubmit(values: VerifyEmailValues) {
    verifyEmail.mutate(values, {
      onSuccess: () => {
        clearPendingEmail();
        toast.success("E-mail confirmado.");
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
            id="verify-email"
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
              id="verify-code"
              label="Código de 6 dígitos"
              description="O código vale por 15 minutos."
              error={fieldState.error?.message}
              render={(fieldControl) => <CodeInput {...fieldControl} {...field} />}
            />
          )}
        />
        <FormError message={verifyEmail.isError ? getErrorMessage(verifyEmail.error) : null} />
        <SubmitButton pending={verifyEmail.isPending}>Confirmar e-mail</SubmitButton>
      </form>
      <ResendCodeButton flow="verify" getEmail={emailForResend} />
    </>
  );
}
