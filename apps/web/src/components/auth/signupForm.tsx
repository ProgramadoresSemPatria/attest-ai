"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm, useWatch } from "react-hook-form";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { PasswordInput } from "@/components/common/passwordInput";
import { SubmitButton } from "@/components/common/submitButton";
import { ROUTES } from "@/constants/routes";
import { useSignup } from "@/hooks/useSignup";
import { type SignupValues, SignupValuesSchema } from "@/schemas/auth";
import { getErrorMessage } from "@/utils/errorMessage";
import { setPendingEmail } from "@/utils/pendingEmail";

import { PasswordRequirements } from "./passwordRequirements";

export function SignupForm() {
  const router = useRouter();
  const signup = useSignup();
  const {
    control,
    register,
    handleSubmit,
    formState: { errors, isSubmitted },
  } = useForm<SignupValues>({
    resolver: zodResolver(SignupValuesSchema),
    defaultValues: { email: "", password: "" },
  });
  const password = useWatch({ control, name: "password" });

  function onSubmit(values: SignupValues) {
    signup.mutate(values, {
      // Same answer for a new and a known e-mail (BR-011): the code page never says which.
      onSuccess: () => {
        setPendingEmail(values.email);
        router.push(ROUTES.VERIFY_EMAIL);
      },
    });
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
      <FormField
        id="signup-email"
        label="E-mail"
        type="email"
        autoComplete="email"
        error={errors.email?.message}
        {...register("email")}
      />
      <FormField
        id="signup-password"
        label="Senha"
        error={errors.password?.message}
        description={<PasswordRequirements password={password} showErrors={isSubmitted} />}
        render={(fieldControl) => (
          <PasswordInput {...fieldControl} autoComplete="new-password" {...register("password")} />
        )}
      />
      <FormError message={signup.isError ? getErrorMessage(signup.error) : null} />
      <SubmitButton pending={signup.isPending}>Criar conta</SubmitButton>
    </form>
  );
}
