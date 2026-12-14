"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { PasswordInput } from "@/components/common/passwordInput";
import { SubmitButton } from "@/components/common/submitButton";
import { ROUTES } from "@/constants/routes";
import { useChangePassword } from "@/hooks/useChangePassword";
import { type ChangePasswordValues, ChangePasswordValuesSchema } from "@/schemas/auth";
import { getErrorMessage } from "@/utils/errorMessage";

import { PasswordRequirements } from "./passwordRequirements";

export function ChangePasswordForm() {
  const router = useRouter();
  const changePassword = useChangePassword();
  const {
    control,
    register,
    handleSubmit,
    formState: { errors, isSubmitted },
  } = useForm<ChangePasswordValues>({
    resolver: zodResolver(ChangePasswordValuesSchema),
    defaultValues: { currentPassword: "", newPassword: "" },
  });
  const newPassword = useWatch({ control, name: "newPassword" });

  function onSubmit(values: ChangePasswordValues) {
    changePassword.mutate(values, {
      onSuccess: () => {
        toast.success("Senha alterada. Os outros dispositivos foram desconectados.");
        router.replace(ROUTES.HOME);
      },
    });
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
      <FormField
        id="current-password"
        label="Senha atual"
        error={errors.currentPassword?.message}
        render={(fieldControl) => (
          <PasswordInput {...fieldControl} autoComplete="current-password" {...register("currentPassword")} />
        )}
      />
      <FormField
        id="new-password"
        label="Nova senha"
        error={errors.newPassword?.message}
        description={<PasswordRequirements password={newPassword} showErrors={isSubmitted} />}
        render={(fieldControl) => (
          <PasswordInput {...fieldControl} autoComplete="new-password" {...register("newPassword")} />
        )}
      />
      <FormError message={changePassword.isError ? getErrorMessage(changePassword.error) : null} />
      <p className="text-sm text-muted-foreground">
        Ao salvar, você continua conectado aqui, e a conta sai dos outros dispositivos.
      </p>
      <SubmitButton pending={changePassword.isPending}>Salvar nova senha</SubmitButton>
    </form>
  );
}
