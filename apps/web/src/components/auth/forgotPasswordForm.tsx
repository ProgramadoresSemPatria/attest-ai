"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { SubmitButton } from "@/components/common/submitButton";
import { ROUTES } from "@/constants/routes";
import { useForgotPassword } from "@/hooks/useForgotPassword";
import { type ForgotPasswordValues, ForgotPasswordValuesSchema } from "@/schemas/auth";
import { getErrorMessage } from "@/utils/errorMessage";
import { setPendingEmail } from "@/utils/pendingEmail";

export function ForgotPasswordForm() {
  const router = useRouter();
  const forgotPassword = useForgotPassword();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ForgotPasswordValues>({
    resolver: zodResolver(ForgotPasswordValuesSchema),
    defaultValues: { email: "" },
  });

  function onSubmit(values: ForgotPasswordValues) {
    forgotPassword.mutate(values, {
      // Same answer for a known and an unknown e-mail (BR-013).
      onSuccess: () => {
        setPendingEmail(values.email);
        router.push(ROUTES.RESET_PASSWORD);
      },
    });
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
      <FormField
        id="forgot-email"
        label="E-mail"
        type="email"
        autoComplete="email"
        error={errors.email?.message}
        {...register("email")}
      />
      <FormError message={forgotPassword.isError ? getErrorMessage(forgotPassword.error) : null} />
      <SubmitButton pending={forgotPassword.isPending}>Enviar código</SubmitButton>
    </form>
  );
}
