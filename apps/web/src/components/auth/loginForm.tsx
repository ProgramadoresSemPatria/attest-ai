"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { MailWarning } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { PasswordInput } from "@/components/common/passwordInput";
import { SubmitButton } from "@/components/common/submitButton";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { ERROR_CODES } from "@/constants/errorCodes";
import { ROUTES } from "@/constants/routes";
import { useLogin } from "@/hooks/useLogin";
import { useResendVerification } from "@/hooks/useResendVerification";
import { cn } from "@/lib/utils";
import { type LoginValues, LoginValuesSchema } from "@/schemas/auth";
import { getErrorMessage, hasErrorCode } from "@/utils/errorMessage";
import { setPendingEmail } from "@/utils/pendingEmail";

/** A successful login stores the session; the page then sends the person home. */
export function LoginForm() {
  const router = useRouter();
  const login = useLogin();
  const resendVerification = useResendVerification();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginValues>({
    resolver: zodResolver(LoginValuesSchema),
    defaultValues: { email: "", password: "" },
  });

  function onSubmit(values: LoginValues) {
    resendVerification.reset();
    login.mutate(values);
  }

  // The right password for an account whose e-mail was never confirmed (BR-011).
  const notVerifiedEmail = hasErrorCode(login.error, ERROR_CODES.EMAIL_NOT_VERIFIED)
    ? (login.variables?.email ?? null)
    : null;

  function sendVerificationCode() {
    if (!notVerifiedEmail) return;
    resendVerification.mutate(
      { email: notVerifiedEmail },
      {
        onSuccess: () => {
          setPendingEmail(notVerifiedEmail);
          router.push(ROUTES.VERIFY_EMAIL);
        },
        onError: (error) => toast.error(getErrorMessage(error)),
      },
    );
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
      <FormField
        id="login-email"
        label="E-mail"
        type="email"
        autoComplete="email"
        error={errors.email?.message}
        {...register("email")}
      />
      <div className="flex flex-col gap-1">
        <FormField
          id="login-password"
          label="Senha"
          error={errors.password?.message}
          render={(control) => (
            <PasswordInput {...control} autoComplete="current-password" {...register("password")} />
          )}
        />
        <Link
          href={ROUTES.FORGOT_PASSWORD}
          className={cn(
            buttonVariants({ variant: "link" }),
            "h-11 self-end px-0 text-muted-foreground hover:text-foreground sm:h-8",
          )}
        >
          Esqueci minha senha
        </Link>
      </div>
      {notVerifiedEmail ? (
        <Alert>
          <MailWarning aria-hidden />
          <AlertTitle>Seu e-mail ainda não foi confirmado.</AlertTitle>
          <AlertDescription className="flex flex-col items-start gap-3">
            <p>Enviaremos um código de verificação para confirmar o e-mail e entrar.</p>
            <Button
              type="button"
              variant="outline"
              onClick={sendVerificationCode}
              disabled={resendVerification.isPending}
              aria-busy={resendVerification.isPending || undefined}
              className="h-11 sm:h-8"
            >
              Enviar código de verificação
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <FormError message={login.isError ? getErrorMessage(login.error) : null} />
      )}
      <SubmitButton pending={login.isPending}>Entrar</SubmitButton>
    </form>
  );
}
